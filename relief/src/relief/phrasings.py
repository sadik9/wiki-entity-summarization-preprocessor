"""Infobox premise phrasings (Plan A, decision 2026-12-02): reworded R5 premises for unambiguous infobox fields.

    relief templates phrasings --out /runs/bank/<name> --usage-run RUN

Rules (agreed):
1. One phrasing per (infobox template, field), written from the field alone: the generator sees the field name and
   example values, never a Wikidata property. The same premise is then tested against every candidate property.
2. Only fields with one clear meaning are reworded: the infobox field statistic's top property must reach share >=
   MIN_SHARE, Wilson lower bound >= MIN_LB, on >= MIN_PAGES linked pages. All other fields keep the literal premise
   "{root}'s {field}: {value}.".
3. The user reviews the phrasing table (reviewed = False until then).
Phase 3 compares literal and reworded premises on the gold set's infobox items before one is chosen.
"""
from __future__ import annotations

import csv
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

from relief.infobox_stats import normalize_field
from relief.templates import Generator, parse_answer  # noqa: F401  (parse_answer: same JSON extraction)

MIN_SHARE, MIN_LB, MIN_PAGES = 0.6, 0.5, 30
COLUMNS = ["template", "field", "raw_field", "instances", "pages_with_link", "top_share", "top_lb", "phrasing",
           "format_ok", "format_issue", "reviewed"]

PROMPT = """Infobox fields on Wikipedia state facts about the article's subject. Turn this field into one plain English sentence pattern.

Infobox template: {template}
Field name: {raw_field}
Example values:
{examples}

Write one sentence pattern that says exactly what this field states about the article's subject, using {{root}} for the subject and {{value}} for the field's value.
Rules: start with {{root}}; use {{root}} and {{value}} exactly once each; one sentence ending with a period; say only what the field name means, nothing more specific; no hedging.
Answer with JSON only: {{"phrasing": "..."}}"""


def phrasing_issue(phrasing: str) -> str | None:
    if phrasing.count("{root}") != 1 or phrasing.count("{value}") != 1:
        return "placeholders"
    if re.search(r"\{(?!root\}|value\})[^}]*\}", phrasing):
        return "unknown_placeholder"
    if not phrasing.startswith("{root}"):
        return "wrong_start"
    if not phrasing.endswith("."):
        return "no_period"
    if re.search(r"[.!?]\s+\S", phrasing[:-1]):
        return "several_sentences"
    return None


def field_examples(instances: list[dict], per_field: int = 5) -> tuple[dict, Counter, dict]:
    """(template, normalised field) -> example values, instance counts, most common raw field name."""
    examples, counts, raw_names = defaultdict(list), Counter(), defaultdict(Counter)
    for inst in sorted(instances, key=lambda i: (i["root"], i["unit"])):
        if inst["evidence_type"] != "infobox":
            continue
        template, param = inst["unit"][3:].split("|", 1)
        key = (template, normalize_field(param))
        counts[key] += 1
        raw_names[key][param] += 1
        value = inst["evidence"].split(": ", 1)[-1]
        if value not in examples[key] and len(examples[key]) < per_field:
            examples[key].append(value)
    return examples, counts, {k: c.most_common(1)[0][0] for k, c in raw_names.items()}


def eligible_fields(pg, keys) -> dict[tuple[str, str], tuple[int, float, float]]:
    """(template, field) -> (pages_with_link, top share, top Wilson bound) for fields with one clear meaning."""
    with pg.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT ON (template, field) template, field, pages_with_link, share, wilson_lb "
            "FROM relief_infobox_field_stats ORDER BY template, field, pages_match DESC")
        top = {(t, f): (n, s, lb) for t, f, n, s, lb in cursor.fetchall()}
    return {k: top[k] for k in keys if k in top and top[k][0] >= MIN_PAGES and top[k][1] >= MIN_SHARE
            and top[k][2] >= MIN_LB}


def generate(pg, out: Path, instances: list[dict], batch_size: int = 16) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    start = time.time()
    examples, counts, raw = field_examples(instances)
    eligible = eligible_fields(pg, counts)
    keys = sorted(eligible, key=lambda k: -counts[k])
    prompts = [PROMPT.format(template=t, raw_field=raw[(t, f)],
                             examples="\n".join(f"- {v}" for v in examples[(t, f)])) for t, f in keys]
    answers = Generator().generate(prompts, batch_size, max_new_tokens=80) if prompts else []
    rows = []
    with open(out / "phrasings_generation.jsonl", "w", encoding="utf-8") as log:
        for (t, f), prompt, answer in zip(keys, prompts, answers):
            try:
                phrasing = str(json.loads(answer[answer.index("{"):answer.rindex("}") + 1]).get("phrasing", "")).strip()
            except ValueError:
                phrasing = ""
            issue = phrasing_issue(phrasing) if phrasing else "unparsable"
            n, share, lb = eligible[(t, f)]
            rows.append({"template": t, "field": f, "raw_field": raw[(t, f)], "instances": counts[(t, f)],
                         "pages_with_link": n, "top_share": round(share, 3), "top_lb": round(lb, 3),
                         "phrasing": phrasing, "format_ok": issue is None, "format_issue": issue or "",
                         "reviewed": False})
            log.write(json.dumps({"template": t, "field": f, "prompt": prompt, "answer": answer},
                                 ensure_ascii=False) + "\n")
    with open(out / "phrasings.tsv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    infobox_instances = sum(counts.values()) or 1
    return {"fields_in_usage_run": len(counts), "eligible_fields": len(keys),
            "instance_share_reworded": round(sum(counts[k] for k in keys) / infobox_instances, 3),
            "format_ok": sum(r["format_ok"] for r in rows),
            "thresholds": {"min_share": MIN_SHARE, "min_lb": MIN_LB, "min_pages": MIN_PAGES},
            "seconds": round(time.time() - start)}
