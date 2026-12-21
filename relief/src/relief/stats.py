"""Phase 4 statistics: RELIEF summaries vs the original WikES ground truth (the authors' SUMMARY edges).

    relief stats --run-id RUN [--seeds seeds/wikies_seeds.csv] [--variant NAME]     <- after `relief summarise`

Per root: RELIEF summaries (and the best-one-per-pair variant), original SUMMARY triples, how many of those have
evidence in the lead or infobox, and the overlap. An original triple counts as covered when RELIEF keeps it or its
inverse/symmetric twin (`collapsed_from`). Per seed set (a seed in several sets counts in each) and over all unique
seeds: totals, per-root mean/median, roots with >= MIN_SUMMARIES summaries (variant A keeps only those), and the
predicates that differ most. Writes <run>/summaries/stats.json and per_root.csv.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from relief.csvio import read_csv

MIN_SUMMARIES = 10                      # policy §8: roots below this are dropped from variant A


def _triples(rows) -> set:
    return {(r["subject"], r["predicate"], r["object"]) for r in rows}


def per_root(instances: list[dict], reports: list[dict], summaries: list[dict], memberships: dict) -> list[dict]:
    with_evidence = defaultdict(set)
    for i in instances:
        if i["in_original_gt"]:
            with_evidence[i["root"]].add((i["subject"], i["predicate"], i["object"]))
    relief, covered = defaultdict(set), defaultdict(set)
    best = Counter()
    for s in summaries:
        triple = (s["subject"], s["predicate"], s["object"])
        relief[s["root"]].add(triple)
        covered[s["root"]].add(triple)
        for twin in s.get("collapsed_from", "").split():
            covered[s["root"]].add(tuple(twin.split("|")))
        best[s["root"]] += str(s.get("best_per_pair")) == "True"
    rows = []
    for rep in reports:
        q = rep["root"]
        original = with_evidence[q] | {tuple(t) for t in rep.get("original_gt_without_evidence", [])}
        rows.append({"root": q, "label": rep.get("label") or "", "seed_sets": "|".join(memberships.get(q, [])),
                     "article": "error" not in rep, "infobox": "yes" if rep.get("infobox_fields") else "no", "relief": len(relief[q]), "relief_best_per_pair": best[q],
                     "original": len(original), "original_with_evidence": len(with_evidence[q] & original),
                     "original_in_relief": len(original & covered[q]),
                     "relief_in_original": len(relief[q] & original),
                     "_relief": relief[q], "_original": original, "_covered": covered[q]})
    return rows


def _share(a: int, b: int):
    return round(a / b, 4) if b else None


def aggregate(rows: list[dict]) -> dict:
    relief = [r["relief"] for r in rows if r["article"]]
    original = [r["original"] for r in rows]
    tot = lambda k: sum(r[k] for r in rows)
    only_relief, only_original = Counter(), Counter()
    for r in rows:
        only_relief.update(t[1] for t in r["_relief"] - r["_original"])
        only_original.update(t[1] for t in r["_original"] - r["_covered"])
    return {
        "roots": len(rows), "roots_without_article": sum(not r["article"] for r in rows),
        f"roots_with_at_least_{MIN_SUMMARIES}": sum(r["relief"] >= MIN_SUMMARIES for r in rows),
        "relief_summaries": tot("relief"), "relief_best_per_pair": tot("relief_best_per_pair"),
        "original_summaries": tot("original"),
        "relief_per_root_mean": round(statistics.mean(relief), 2) if relief else None,
        "relief_per_root_median": statistics.median(relief) if relief else None,
        "original_per_root_mean": round(statistics.mean(original), 2) if original else None,
        "original_per_root_median": statistics.median(original) if original else None,
        "original_with_evidence": _share(tot("original_with_evidence"), tot("original")),
        "original_in_relief": _share(tot("original_in_relief"), tot("original")),
        "relief_in_original": _share(tot("relief_in_original"), tot("relief")),
        "new_in_relief": tot("relief") - tot("relief_in_original"),
        "top_predicates_only_relief": only_relief.most_common(10),
        "top_predicates_only_original": only_original.most_common(10),
    }


def seed_set_stats(run_dir: Path, seeds: Path, variant: str | None = None) -> dict:
    folder = run_dir / "summaries" / variant if variant else run_dir / "summaries"
    listed = {r["qid"]: r for r in read_csv(seeds)}
    memberships = {q: [s for s in r.get("seed_sets", "").split("|") if s] for q, r in listed.items()}
    with open(run_dir / "instances.jsonl", encoding="utf-8") as f:
        instances = [json.loads(line) for line in f]
    with open(run_dir / "roots.jsonl", encoding="utf-8") as f:
        reports = [r for r in map(json.loads, f) if not r.get("skipped")]           # above --max-edges: never extracted
    with open(folder / "summaries.tsv", encoding="utf-8", newline="") as f:
        summaries = list(csv.DictReader(f, delimiter="\t"))
    rows = per_root(instances, reports, summaries, memberships)
    if rows and not any(r["root"] in listed for r in rows):
        raise ValueError(f"none of this run's roots is in {seeds}; give the run's own seed file with --seeds")
    for r in rows:
        r["topic"] = listed.get(r["root"], {}).get("categories", "").split("|")[0] or "unknown"

    def level_5(column: str) -> dict:
        out = {}
        for value in sorted({r[column] for r in rows}):
            group = [r["relief"] >= MIN_SUMMARIES for r in rows if r[column] == value]
            out[value] = {"roots": len(group), "enough_summaries": sum(group), "share": _share(sum(group), len(group))}
        return out

    sets = sorted({s for r in rows for s in r["seed_sets"].split("|") if s})
    result = {"run": run_dir.name, "min_summaries": MIN_SUMMARIES, "all": aggregate(rows),
              "level_5_by_topic": level_5("topic"), "level_5_by_infobox": level_5("infobox"),
              "per_set": {s: aggregate([r for r in rows if s in r["seed_sets"].split("|")]) for s in sets}}
    out = folder
    (out / "stats.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    columns = [k for k in rows[0] if not k.startswith("_")] if rows else []
    with open(out / "per_root.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {k: v for k, v in result.items()}
