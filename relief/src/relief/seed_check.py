"""Is this seed set usable? Levels 1 and 2 of a new seed set, from its extraction run (no GPU, no manual work).

    relief seeds check --run-id RUN --bank /runs/bank/<name> [--reference seeds-v1] [--write-run NAME]

Level 1, enough facts: how many facts a root would get if every candidate were accepted (inverse and symmetric twins
    count once). A root below MIN_FACTS can't enter a ground truth whatever τ and the templates are.
Level 2, templates: the share of instances whose (property, direction) row is reviewed, and how many rows are missing
    for 99%, over the roots that pass level 1.
It also lists infobox fields and neighbour classes that the reference run never met, most used first: a new kind of
root brings new kinds of fields (this is how image and caption fields of countries were found).

Written: <run>/seed_check.json and seed_check_roots.csv. --write-run copies the run without the roots that fail level
1 (instances, roots, scores), so nothing has to be extracted or scored again.
"""
from __future__ import annotations

import csv
import json
import shutil
import statistics
from collections import Counter
from pathlib import Path

from relief.review import reviewed_rows
from relief.summaries import collapse, edges

MIN_FACTS = 10                 # policy §8
COVERAGE = 0.99


def _lines(path: Path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def possible_facts(instances: list[dict], relations) -> Counter:
    """root -> distinct facts if every instance were accepted."""
    accepted = edges([{**{k: i[k] for k in ("root", "subject", "predicate", "object")}, "score": 1.0, "accepted": True}
                      for i in instances])
    return Counter(e["root"] for e in collapse(accepted, relations))


def rows_to_review(instances: list[dict], reviewed: set, coverage: float = COVERAGE) -> dict:
    usage = Counter((i["predicate"], "forward" if i["root_is_subject"] else "inverse") for i in instances)
    total = sum(usage.values()) or 1
    covered = sum(n for key, n in usage.items() if key in reviewed)
    result = {"instances": sum(usage.values()), "reviewed_coverage": round(covered / total, 4), "rows_to_review": 0}
    for n in sorted((n for key, n in usage.items() if key not in reviewed), reverse=True):
        if covered / total >= coverage:
            break
        covered += n
        result["rows_to_review"] += 1
    return result


def new_fields(instances: list[dict], reference: set, minimum: int = 10) -> list[dict]:
    """Infobox fields the reference run never met, with an example, most used first."""
    seen, example = Counter(), {}
    for i in instances:
        if i["evidence_type"] == "infobox":
            field = i["unit"].split("|", 1)[-1]
            if field not in reference:
                seen[field] += 1
                example.setdefault(field, i["evidence"][:120])
    return [{"field": f, "instances": n, "example": example[f]} for f, n in seen.most_common() if n >= minimum]


def check(run_dir: Path, bank_rows: list[dict], relations, reference_dir: Path | None = None,
          class_labels=lambda qids: {}) -> tuple[dict, set]:
    """(result, roots that pass level 1). class_labels(qids) -> {qid: label}"""
    instances, reports = list(_lines(run_dir / "instances.jsonl")), list(_lines(run_dir / "roots.jsonl"))
    facts = possible_facts(instances, relations)
    usable = {r["root"] for r in reports if facts[r["root"]] >= MIN_FACTS}
    extracted = [r for r in reports if "error" not in r]
    box = {r["root"]: r.get("infobox_fields", 0) > 0 for r in extracted}
    reviewed = reviewed_rows(bank_rows)
    kept = [i for i in instances if i["root"] in usable]
    result = {
        "run": run_dir.name, "roots": len(reports), "extracted": len(extracted),
        "skipped_max_edges": [{k: r.get(k) for k in ("root", "label", "edges")} for r in reports if r.get("skipped")],
        "other_errors": [{k: r.get(k) for k in ("root", "label", "error")} for r in reports
                         if "error" in r and not r.get("skipped")],
        "level_1": {"minimum": MIN_FACTS, "roots_that_can_reach_it": len(usable),
                    "share": round(len(usable) / len(extracted), 4) if extracted else None,
                    "median_possible_facts": statistics.median(facts[r["root"]] for r in extracted) if extracted else None,
                    "with_infobox": [sum(box[q] for q in usable), sum(box.values())],
                    "without_infobox": [sum(not box[q] for q in usable), sum(not b for b in box.values())]},
        "level_2": {"target": COVERAGE, "usable_roots": rows_to_review(kept, reviewed),
                    "all_roots": rows_to_review(instances, reviewed)},
        "properties_missing_in_bank": sorted({i["predicate"] for i in instances} - {r["property_id"] for r in bank_rows}),
    }
    if reference_dir is not None:
        old_fields = {i["unit"].split("|", 1)[-1] for i in _lines(reference_dir / "instances.jsonl")
                      if i["evidence_type"] == "infobox"}
        old_classes, classes, met = set(), Counter(), {}
        for r in _lines(reference_dir / "roots.jsonl"):
            old_classes.update(r.get("neighbour_classes", {}))
        for r in reports:
            classes.update(r.get("neighbour_classes", {}))
            for c in r.get("neighbour_classes", {}):
                met.setdefault(c, r.get("label"))
        new = [c for c, _ in classes.most_common() if c not in old_classes][:100]
        names = class_labels(new)
        result["not_in_reference"] = {
            "reference": reference_dir.name, "infobox_fields": new_fields(kept, old_fields),
            "neighbour_classes": [{"class": c, "label": names.get(c), "neighbours": classes[c],
                                   "example_root": met[c]} for c in new]}
    with open(run_dir / "seed_check_roots.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["qid", "label", "edges", "infobox", "instances", "possible_facts", "usable", "problem"])
        for r in sorted(reports, key=lambda r: -facts[r["root"]]):
            writer.writerow([r["root"], r.get("label") or "", r.get("edges") if r.get("edges") is not None else "",
                             box.get(r["root"], ""), r.get("instances", 0), facts[r["root"]], r["root"] in usable,
                             r.get("error", "")])
    (run_dir / "seed_check.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result, usable


def write_run(run_dir: Path, target: Path, roots: set) -> dict:
    """A copy of the run with only these roots: instances, reports and every scores folder."""
    if target.exists():
        raise FileExistsError(f"{target} exists already; choose another --write-run name")
    final, target = target, target.with_name(target.name + ".partial")          # an interrupted copy never looks done
    shutil.rmtree(target, ignore_errors=True)
    files = ["instances.jsonl", "roots.jsonl"] + [str(p.relative_to(run_dir)) for p in run_dir.glob("scores/*/pairs.jsonl")]
    counts = {}
    for name in files:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        with open(run_dir / name, encoding="utf-8") as source, open(target / name, "w", encoding="utf-8") as out:
            counts[Path(name).as_posix()] = 0
            for line in source:
                if json.loads(line)["root"] in roots:
                    out.write(line)
                    counts[Path(name).as_posix()] += 1
    origin = {"derived_from": run_dir.name, "kept": f"roots that can reach {MIN_FACTS} facts"}
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    (target / "manifest.json").write_text(json.dumps({
        **manifest, **origin, "seeds": len(roots), "instances": counts["instances.jsonl"]}, indent=2), encoding="utf-8")
    for path in run_dir.glob("scores/*/manifest.json"):
        scores = json.loads(path.read_text(encoding="utf-8"))
        pairs = counts.get((path.parent.relative_to(run_dir) / "pairs.jsonl").as_posix())
        (target / path.relative_to(run_dir)).write_text(json.dumps({
            **scores, **origin, "run": final.name, "instances": counts["instances.jsonl"], "pairs": pairs},
            indent=2), encoding="utf-8")
    target.rename(final)
    return {"written": str(final), "roots": len(roots), "lines": counts}
