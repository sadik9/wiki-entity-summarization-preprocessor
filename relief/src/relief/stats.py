"""Phase 4 statistics: RELIEF summaries vs the original WikES ground truth (the authors' SUMMARY edges).

    relief stats --run-id RUN [--seeds seeds/wikies_seeds.csv] [--variant NAME] [--minus OTHER]     <- after `relief summarise`

Per root: RELIEF summaries (and the best-one-per-pair variant), original SUMMARY triples, how many of those have
evidence in the lead or infobox, and the overlap. An original triple counts as covered when RELIEF keeps it or its
inverse/symmetric twin (`collapsed_from`). Per seed set (a seed in several sets counts in each) and over all unique
seeds: totals, per-root mean/median, roots with >= MIN_SUMMARIES summaries (variant A keeps only those), and the
predicates that differ most. Writes <run>/summaries/stats.json and per_root.csv.

--minus: facts kept, gone and new against another variant of the run, and the roots that reach or lose MIN_SUMMARIES. A fact that the
other variant states the other way round (`collapsed_from`) is kept.

Without any label: relations of which nearly nothing or nearly everything is accepted (acceptance.csv of `summarise`). The first
are often lost because of a badly worded template, the second pass unchecked; both deserve a look before labels are made.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from relief.csvio import read_csv, read_table

MIN_SUMMARIES = 10                      # policy §8: roots below this are dropped from variant A
FEW, NEARLY_ALL, ENOUGH = 0.02, 0.95, 100       # shares accepted that deserve a look, for relations with this many instances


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


def _top(predicates: Counter, n: int = 10) -> list[tuple]:
    """The most frequent ones; equally frequent ones in a fixed order."""
    return sorted(predicates.items(), key=lambda x: (-x[1], x[0]))[:n]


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
        "top_predicates_only_relief": _top(only_relief),
        "top_predicates_only_original": _top(only_original),
    }


def acceptance_warnings(rows: list[dict]) -> dict:
    """Relations (rows of acceptance.csv) with enough instances of which nearly nothing or nearly everything is accepted."""
    big = [r for r in rows if int(r["instances"]) >= ENOUGH]
    name = lambda r: f"{r['property_id']} {r['direction']}: {r['accepted']} of {r['instances']}"
    return {"nearly_nothing_accepted": [name(r) for r in big if float(r["share"]) <= FEW],
            "nearly_everything_accepted": [name(r) for r in big if float(r["share"]) >= NEARLY_ALL]}


def _facts(folder: Path) -> dict:
    """Each fact of a variant with its twins, the same fact stated the other way round (collapsed_from)."""
    with open(folder / "summaries.tsv", encoding="utf-8", newline="") as f:
        return {(r["root"], r["subject"], r["predicate"], r["object"]):
                {(r["root"], *twin.split("|")) for twin in (r.get("collapsed_from") or "").split()} for r in csv.DictReader(f, delimiter="\t")}


def difference(new: dict, old: dict, labels: dict) -> dict:
    """Facts and roots of one variant against another one; fact -> its twins, which count as the same fact."""
    now, before = Counter(f[0] for f in new), Counter(f[0] for f in old)
    top = lambda facts: _top(Counter(f[2] for f in facts))
    name = lambda q: labels.get(q) or q
    stated = lambda facts: set(facts).union(*facts.values())
    without = lambda facts, others: {f for f, twins in facts.items() if not ({f} | twins) & others}
    gone, added = without(old, stated(new)), without(new, stated(old))
    return {"facts_in_both": len(new) - len(added), "facts_gone": len(gone), "facts_new": len(added),
            "top_predicates_gone": top(gone), "top_predicates_new": top(added),
            "roots_that_reach_the_minimum": sorted(name(q) for q in now if before[q] < MIN_SUMMARIES <= now[q]),
            "roots_that_lose_it": sorted(name(q) for q in before if now[q] < MIN_SUMMARIES <= before[q])}


def seed_set_stats(run_dir: Path, seeds: Path, variant: str | None = None, minus: str | None = None) -> dict:
    folder = run_dir / "summaries" / variant if variant else run_dir / "summaries"
    listed = {r["qid"]: r for r in read_table(seeds, ("qid",))}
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
    if minus:
        result["minus"] = {"variant": minus, **difference(_facts(folder), _facts(run_dir / "summaries" / minus), {r["root"]: r["label"] for r in rows})}
    if (folder / "acceptance.csv").exists():                           # summaries made before 2026-12-27 have none
        result["warnings"] = acceptance_warnings(read_csv(folder / "acceptance.csv"))
    out = folder
    (out / "stats.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    columns = [k for k in rows[0] if not k.startswith("_")] if rows else []
    with open(out / "per_root.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {k: v for k, v in result.items()}
