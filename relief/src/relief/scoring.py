"""R5 + R6: NLI scores for every candidate instance of an extract run.

    relief score --run-id pilot-r1r4-v5 --bank /runs/bank/full-v1 [--baseline-bank /runs/bank/full-v1/before-review]
                 [--model roberta|deberta] [--batch-size 64]

R5 premise: prose "{root}: {previous sentence} {sentence}", infobox "{root}'s {field}: {value}." (template_checks).
R5 hypothesis: a bank template, filled with the root's label and the surface form found in the text.

Template sets per (property, direction); every set falls back to the generic sentence when it has no template:
    reviewed    usable templates of --bank (after the human review)
    generated   usable templates of --baseline-bank (the bank before review), only with --baseline-bank
    generic     the generic sentence only
Each (instance, template) pair is scored once, with the sets it belongs to, so every comparison of Phase 3 (template
source, tense, max/mean, τ) runs afterwards without the GPU.

Output: <run>/scores/<model>_<bank>/pairs.jsonl (one line per pair: instance key, template, sets, p_entail, p_neutral,
p_contra) and manifest.json (model + revision, banks, counts, seconds, pairs per second, GPU).
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import relief
from relief.nli import NLI_MODEL, NLI_REVISION, NliScorer
from relief.template_checks import hypothesis_for, premise_for, read_bank

MODELS = {
    "deberta": (NLI_MODEL, NLI_REVISION),
    "roberta": ("FacebookAI/roberta-large-mnli", "2a8f12d27941090092df78e4ba6f0928eb5eac98"),
}
INSTANCE_KEY = ("root", "subject", "predicate", "object", "unit")


def scores_name(model: str, bank: Path, dtype: str = "float32") -> str:
    """One folder per model and bank, so scoring with a new bank keeps the earlier scores."""
    return f"{model if dtype == 'float32' else f'{model}-{dtype}'}_{Path(bank).name}"


def find_scores(run_dir: Path, model: str, bank: Path) -> Path:
    """The scores of this model and bank; runs scored before 2026-12-21 have them in scores/<model>."""
    path = run_dir / "scores" / scores_name(model, bank)
    if path.exists():
        return path
    old = run_dir / "scores" / model
    if (old / "manifest.json").exists():
        used = Path(json.loads((old / "manifest.json").read_text(encoding="utf-8")).get("bank", "")).name
        if used == Path(bank).name:
            return old
        raise FileNotFoundError(f"{old} was scored with bank {used!r}, not {Path(bank).name!r}")
    raise FileNotFoundError(f"no {model} scores for bank {Path(bank).name!r} in {run_dir / 'scores'}")


def template_sets(bank_rows: list[dict], baseline_rows: list[dict] | None) -> dict:
    """(property, direction) -> {set name: [templates]}; the generic sentence where a set has none."""
    generic = {r["property_id"]: r["template"] for r in bank_rows if r["source"] == "generic"}
    sets = {"reviewed": _usable(bank_rows, {"generated", "reviewed"})}
    if baseline_rows is not None:
        sets["generated"] = _usable(baseline_rows, {"generated"})
    keys = {(r["property_id"], d) for r in bank_rows for d in ("forward", "inverse")}
    out = {}
    for key in keys:
        fallback = [generic[key[0]]] if key[0] in generic else []
        out[key] = {name: templates.get(key) or fallback for name, templates in sets.items()}
        out[key]["generic"] = fallback
    return out


def _usable(rows: list[dict], sources: set) -> dict:
    found = defaultdict(list)
    for r in rows:
        if r["source"] in sources and str(r.get("usable")) == "True" and r["template"] not in found[
                (r["property_id"], r["direction"])]:
            found[(r["property_id"], r["direction"])].append(r["template"])
    return found


def build_pairs(instances: list[dict], labels: dict, sets: dict) -> tuple[list[dict], list[str]]:
    """One entry per unique (instance, template); missing properties are reported, never skipped silently."""
    pairs, missing = [], set()
    for inst in instances:
        direction = "forward" if inst["root_is_subject"] else "inverse"
        per_set = sets.get((inst["predicate"], direction))
        if not per_set or not any(per_set.values()):
            missing.add(inst["predicate"])
            continue
        root_label = labels.get(inst["root"]) or inst["root"]
        premise = premise_for(inst, root_label)
        member = defaultdict(list)
        for name, templates in per_set.items():
            for t in templates:
                member[t].append(name)
        for template, names in member.items():
            pairs.append({**{k: inst[k] for k in INSTANCE_KEY}, "template": template, "sets": sorted(names),
                          "premise": premise, "hypothesis": hypothesis_for(template, inst, root_label)})
    return pairs, sorted(missing)


def score_run(pg, run_dir: Path, bank: Path, baseline: Path | None, model: str, git_commit: str,
              device: str = "auto", batch_size: int = 64, dtype: str = "float32") -> dict:
    with open(run_dir / "instances.jsonl", encoding="utf-8") as f:
        instances = [json.loads(line) for line in f]
    with pg.cursor() as cursor:
        cursor.execute("SELECT name, label FROM subjects WHERE name = ANY(%s)", (sorted({i["root"] for i in instances}),))
        labels = dict(cursor.fetchall())
    sets = template_sets(read_bank(bank), read_bank(baseline) if baseline else None)
    pairs, missing = build_pairs(instances, labels, sets)

    name, revision = MODELS[model]
    scorer = NliScorer(name, revision, device=device, dtype=dtype)
    start = time.time()
    scores = scorer.score([(p["premise"], p["hypothesis"]) for p in pairs], batch_size)
    seconds = time.time() - start

    out = run_dir / "scores" / scores_name(model, bank, scorer.dtype)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "pairs.jsonl", "w", encoding="utf-8") as f:
        for pair, (p_e, p_n, p_c) in zip(pairs, scores):
            f.write(json.dumps({**pair, "p_entail": round(p_e, 6), "p_neutral": round(p_n, 6),
                                "p_contra": round(p_c, 6)}, ensure_ascii=False) + "\n")
    import torch
    manifest = {"relief": relief.__version__, "git_commit": git_commit, "run": run_dir.name,
                "model": name, "revision": revision, "device": scorer.device, "dtype": scorer.dtype,
                "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                "bank": str(bank), "baseline_bank": str(baseline) if baseline else None,
                "instances": len(instances), "pairs": len(pairs), "missing_properties": missing,
                "pairs_per_set": {s: sum(s in p["sets"] for p in pairs) for s in ("reviewed", "generated", "generic")},
                "seconds": round(seconds, 1), "pairs_per_second": round(len(pairs) / seconds, 1) if seconds else None,
                "batch_size": batch_size, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
