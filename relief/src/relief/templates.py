"""Template bank (Phase 2): NLI hypothesis templates for every item-valued property, in both directions.

    relief templates generate --out /runs/bank/<name> [--properties P19 P26 ...] [--top N --usage-run RUN]

A template is a sentence with the placeholders {subject} and {object}. Direction says which placeholder starts it:
'forward' starts with {subject}, 'inverse' with {object}; R5 uses the one that starts with the root (the premise is
about the root). Every property also gets the generic fallback "{subject}'s {label} is {object}." (RELIEF-plan §4).

Generation: a local instruction-tuned model, greedy decoding (temperature 0), thinking off; the prompt shows the
property's label, description, aliases and real example triples. Every template then gets the format checks (A5,
part 1). Output folder: bank.tsv, generation.jsonl (prompt + raw answer per property), manifest.json.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

MODEL = "Qwen/Qwen3.8-27B-FP8"
MODEL_REVISION = "c3a462cc3d38cf351f3b26cbd763469eeb74ef81"
DIRECTIONS = ("forward", "inverse")
LEADING = {"forward": "{subject}", "inverse": "{object}"}
MAX_WORDS = 16
BANK_COLUMNS = ["template_id", "property_id", "direction", "rank", "template", "source", "format_ok", "format_issue",
                "reviewed"]

PROMPT = """You write hypothesis templates for a natural-language-inference model that checks whether a sentence expresses a Wikidata statement.

Property {pid} "{label}": {description}
Also called: {aliases}
A statement reads: subject -[{label}]-> object. The property describes the subject; the object is its value.
Real examples, each with how to read it:
{examples}

Write two lists of 3 short, plain English sentences that state exactly this fact and nothing more:
- "forward": each sentence starts with {{subject}}.
- "inverse": each sentence starts with {{object}}.
Rules: use {{subject}} and {{object}} exactly once each; one sentence each, ending with a period; no dates, no hedging, no extra facts; the three sentences of a list must differ.
Answer with JSON only: {{"forward": [...], "inverse": [...]}}"""


@dataclass
class PropertyInfo:
    pid: str
    label: str
    description: str
    aliases: list[str]
    examples: list[tuple[str, str]]        # (subject label, object label)


def prompt_for(prop: PropertyInfo) -> str:
    generic = generic_template(prop.label)
    examples = "\n".join(f"- {s} -[{prop.label}]-> {o}   (read: {generic.format(subject=s, object=o)})"
                         for s, o in prop.examples) or "- (none)"
    return PROMPT.format(pid=prop.pid, label=prop.label, description=prop.description or "(no description)",
                         aliases=", ".join(prop.aliases[:8]) or "(none)", examples=examples)


# labels that are verb or prepositional phrases are read straight ("A is influenced by B"), nouns take "'s"
# ("A's spouse is B"): the triple-reading rule of the annotation guidelines (§3)
PREPOSITIONS = {"of", "in", "by", "at", "for", "to", "from", "on", "with", "after", "as", "into", "about"}


def generic_template(label: str) -> str:
    words = label.split()
    if words and words[-1].lower() in PREPOSITIONS:
        return f"{{subject}} is {label} {{object}}."
    return f"{{subject}}'s {label} is {{object}}."


def format_issue(template: str, direction: str) -> str | None:
    """Why a template fails the format checks, or None (A5, part 1)."""
    if template.count("{subject}") != 1 or template.count("{object}") != 1:
        return "placeholders"
    if re.search(r"\{(?!subject\}|object\})[^}]*\}", template):
        return "unknown_placeholder"
    if not template.startswith(LEADING[direction]):
        return "wrong_start"
    if not template.endswith("."):
        return "no_period"
    if re.search(r"[.!?]\s+\S", template[:-1]):
        return "several_sentences"
    if re.search(r"\d", template):
        return "digits"
    if len(template.split()) > MAX_WORDS:
        return "too_long"
    return None


def parse_answer(answer: str) -> dict[str, list[str]] | None:
    try:
        data = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return {d: [str(t).strip() for t in data.get(d, []) if str(t).strip()] for d in DIRECTIONS}


def bank_rows(prop: PropertyInfo, parsed: dict[str, list[str]] | None) -> list[dict]:
    """Generated templates with their format checks, then the generic fallback. Duplicates are flagged."""
    rows, seen = [], set()
    for direction in DIRECTIONS:
        for rank, template in enumerate((parsed or {}).get(direction, []), 1):
            issue = format_issue(template, direction)
            key = template.casefold()
            if issue is None and key in seen:
                issue = "duplicate"
            seen.add(key)
            rows.append({"template_id": f"{prop.pid}:{direction}:{rank}", "property_id": prop.pid,
                         "direction": direction, "rank": rank, "template": template, "source": "generated",
                         "format_ok": issue is None, "format_issue": issue or "", "reviewed": False})
    rows.append({"template_id": f"{prop.pid}:generic", "property_id": prop.pid, "direction": "forward", "rank": 0,
                 "template": generic_template(prop.label), "source": "generic", "format_ok": True, "format_issue": "",
                 "reviewed": False})
    return rows


# ---- data access
def load_properties(pg, pids: list[str], per_property: int = 5) -> list[PropertyInfo]:
    """Metadata from relief_properties and up to `per_property` sampled examples whose both ends have English labels."""
    with pg.cursor() as cursor:
        cursor.execute("SELECT property_id, label, description, aliases FROM relief_properties "
                       "WHERE property_id = ANY(%s)", (pids,))
        meta = {p: (l or p, d or "", [a for a in (al or "").split("|") if a]) for p, l, d, al in cursor.fetchall()}
        cursor.execute(
            "SELECT property_id, ls, lo FROM (SELECT s.property_id, a.label AS ls, b.label AS lo, row_number() OVER "
            "(PARTITION BY s.property_id ORDER BY md5(s.s || s.o)) AS k FROM relief_property_samples s "
            "JOIN subjects a ON a.name = s.s JOIN subjects b ON b.name = s.o "
            "WHERE s.property_id = ANY(%s) AND a.label IS NOT NULL AND b.label IS NOT NULL) t "
            "WHERE k <= %s", (pids, per_property))
        examples: dict[str, list] = {}
        for pid, s, o in cursor.fetchall():
            examples.setdefault(pid, []).append((s, o))
    return [PropertyInfo(p, *meta[p], examples.get(p, [])) for p in pids if p in meta]


def usage_from_run(run_dir: Path) -> Counter:
    """(property, direction) -> candidate instances in an extract run (direction: the one that starts with the root)."""
    usage: Counter = Counter()
    with open(run_dir / "instances.jsonl", encoding="utf-8") as f:
        for line in f:
            inst = json.loads(line)
            usage[(inst["predicate"], "forward" if inst["root_is_subject"] else "inverse")] += 1
    return usage


# ---- the generator
class Generator:
    """The local LLM, loaded once, split over the visible GPUs (transformers, device_map=auto)."""

    def __init__(self, model: str = MODEL, revision: str = MODEL_REVISION, max_gpu_memory: str = "21GiB"):
        import torch
        from transformers import AutoModelForImageTextToText, AutoTokenizer

        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(model, revision=revision)
        self.tokenizer.padding_side = "left"
        memory = {i: max_gpu_memory for i in range(torch.cuda.device_count())} | {"cpu": "0GiB"}
        self.model = AutoModelForImageTextToText.from_pretrained(model, revision=revision, dtype="auto",
                                                                 device_map="auto", max_memory=memory).eval()
        self.name, self.revision = model, revision

    def _run(self, texts: list[str], max_new_tokens: int) -> list[str]:
        """One batch; on CUDA out-of-memory it is split in halves (greedy decoding: same answers either way)."""
        try:
            batch = self.tokenizer(texts, return_tensors="pt", padding=True).to(self.model.device)
            with self.torch.no_grad():
                out = self.model.generate(**batch, max_new_tokens=max_new_tokens, do_sample=False)
            return [self.tokenizer.decode(seq, skip_special_tokens=True).strip()
                    for seq in out[:, batch["input_ids"].shape[1]:]]
        except self.torch.OutOfMemoryError:
            if len(texts) == 1:
                raise
            batch = out = None
            self.torch.cuda.empty_cache()
            half = len(texts) // 2
            print(f"  out of memory with {len(texts)} prompts: splitting", flush=True)
            return self._run(texts[:half], max_new_tokens) + self._run(texts[half:], max_new_tokens)

    def generate(self, prompts: list[str], batch_size: int = 16, max_new_tokens: int = 320,
                 on_answer=None) -> list[str]:
        """on_answer(i, answer) is called as soon as prompt i is answered (checkpointing)."""
        texts = [self.tokenizer.apply_chat_template([{"role": "user", "content": p}], tokenize=False,
                                                    add_generation_prompt=True, enable_thinking=False) for p in prompts]
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))        # similar lengths -> less padding
        answers: list[str] = [""] * len(texts)
        for start in range(0, len(order), batch_size):
            idx = order[start:start + batch_size]
            for i, answer in zip(idx, self._run([texts[i] for i in idx], max_new_tokens)):
                answers[i] = answer
                if on_answer:
                    on_answer(i, answer)
            print(f"  {min(start + batch_size, len(order))}/{len(order)} prompts", flush=True)
        return answers


CACHE = "answers_cache.jsonl"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def cached_answers(path: Path, props: list[PropertyInfo], prompts: list[str]) -> tuple[list[str], list[int]]:
    """Answers kept from an interrupted run (same property and same prompt only) and the indices still to do."""
    cached = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:          # a line cut off by the crash
                    continue
                cached[(row["property_id"], row["prompt_sha256"])] = row["answer"]
    answers, todo = [], []
    for i, (prop, prompt) in enumerate(zip(props, prompts)):
        answer = cached.get((prop.pid, _sha(prompt)))
        answers.append(answer or "")
        if answer is None:
            todo.append(i)
    return answers, todo


def write_bank(out: Path, rows: list[dict]) -> None:
    with open(out / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BANK_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def generate(pg, out: Path, pids: list[str], git_commit: str, batch_size: int = 16) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    start = time.time()
    props = load_properties(pg, pids)
    prompts = [prompt_for(p) for p in props]
    answers, todo = cached_answers(out / CACHE, props, prompts)
    print(f"{len(props) - len(todo)} answers from {CACHE}, {len(todo)} to generate", flush=True)
    generator = Generator() if todo else None
    load_seconds = time.time() - start
    if todo:
        with open(out / CACHE, "a", encoding="utf-8") as cache:
            def keep(j, answer):
                i = todo[j]
                answers[i] = answer
                cache.write(json.dumps({"property_id": props[i].pid, "prompt_sha256": _sha(prompts[i]),
                                        "answer": answer}, ensure_ascii=False) + "\n")
                cache.flush()
            generator.generate([prompts[i] for i in todo], batch_size, on_answer=keep)
    rows, parsed_ok = [], 0
    with open(out / "generation.jsonl", "w", encoding="utf-8") as log:
        for prop, prompt, answer in zip(props, prompts, answers):
            parsed = parse_answer(answer)
            parsed_ok += parsed is not None
            rows += bank_rows(prop, parsed)
            log.write(json.dumps({"property_id": prop.pid, "prompt": prompt, "answer": answer}, ensure_ascii=False) + "\n")
    write_bank(out, rows)
    generated = [r for r in rows if r["source"] == "generated"]
    manifest = {
        "model": MODEL, "model_revision": MODEL_REVISION, "decoding": "greedy, thinking off",
        "answers_from_cache": len(props) - len(todo),
        "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest()[:16], "git_commit": git_commit,
        "properties": len(props), "answers_parsed": parsed_ok, "templates_generated": len(generated),
        "format_ok": sum(r["format_ok"] for r in generated),
        "format_issues": dict(Counter(r["format_issue"] for r in generated if r["format_issue"])),
        "properties_with_ok_template": {d: len({r["property_id"] for r in generated if r["direction"] == d
                                                and r["format_ok"]}) for d in DIRECTIONS},
        "load_seconds": round(load_seconds), "seconds": round(time.time() - start),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
