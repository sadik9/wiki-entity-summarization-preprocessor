"""Gold-set sampling: stratified annotation sheets from a `relief extract` run (see docs/annotation-guidelines.md).

    relief gold sample --run-id pilot-r1r4-v3 --n 1000 --overlap 300 --calibration 30

Writes <run>/gold/: calibration.csv (both annotators), annotator_A.csv, annotator_B.csv, key.csv (hidden from
annotators: strata, original-GT flag, QIDs), and sample.json (counts per stratum).
"""
from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path

SHEET_COLUMNS = ["item_id", "root_label", "subject_label", "predicate_label", "object_label", "predicate_description",
                 "evidence_type", "evidence", "context", "mention", "found_by", "wikipedia_url",
                 "label", "reason", "note"]


def stratum(instance: dict) -> tuple:
    return (instance["evidence_type"], "link" if instance["mention_source"] == "link" else "unlinked",
            "multi" if instance["multi_predicate"] else "single", "naming" if instance["naming"] else "relation")


def allocate(sizes: dict, total: int, minimum: int) -> dict:
    """Every stratum gets min(size, minimum); the rest is shared in proportion to size."""
    share = {s: min(n, minimum) for s, n in sizes.items()}
    rest = total - sum(share.values())
    spare = {s: n - share[s] for s, n in sizes.items()}
    weight = sum(spare.values()) or 1
    for s in sorted(spare, key=spare.get, reverse=True):
        extra = min(spare[s], round(rest * spare[s] / weight))
        share[s] += extra
    overshoot = sum(share.values()) - total
    for s in sorted(share, key=share.get, reverse=True):
        if overshoot <= 0:
            break
        cut = min(overshoot, share[s] - min(sizes[s], minimum))
        share[s] -= cut
        overshoot -= cut
    return share


def sample(instances: list[dict], n: int, minimum: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    groups = defaultdict(list)
    for instance in instances:
        groups[stratum(instance)].append(instance)
    quota = allocate({s: len(v) for s, v in groups.items()}, min(n, len(instances)), minimum)
    chosen = []
    for s in sorted(groups):
        pool = list(groups[s])
        rng.shuffle(pool)
        chosen += pool[:quota[s]]
    rng.shuffle(chosen)
    return chosen


def write_sheets(run_dir: Path, instances: list[dict], labels: dict, predicates: dict, pages: dict,
                 n: int = 1000, overlap: int = 300, calibration: int = 30, minimum: int = 30, seed: int = 2026) -> dict:
    chosen = sample(instances, n + calibration, minimum, seed)
    out = run_dir / "gold"
    out.mkdir(parents=True, exist_ok=True)

    def row(i: int, inst: dict) -> dict:
        p_label, p_desc = predicates.get(inst["predicate"], (inst["predicate"], ""))
        return {"item_id": f"G{i:04d}", "root_label": labels.get(inst["root"], inst["root"]),
                "subject_label": labels.get(inst["subject"], inst["subject"]), "predicate_label": p_label,
                "object_label": labels.get(inst["object"], inst["object"]), "predicate_description": p_desc or "",
                "evidence_type": inst["evidence_type"], "evidence": inst["evidence"], "context": inst["context"],
                "mention": inst["mention"], "found_by": inst["mention_source"],
                "wikipedia_url": f"https://en.wikipedia.org/?curid={pages.get(inst['root'], '')}",
                "label": "", "reason": "", "note": ""}

    rows = [row(i, inst) for i, inst in enumerate(chosen, 1)]
    calib, main = rows[:calibration], rows[calibration:]
    both, rest = main[:overlap], main[overlap:]
    sheets = {"calibration": calib, "annotator_A": both + rest[::2], "annotator_B": both + rest[1::2]}
    for name, sheet in sheets.items():
        sheet = sorted(sheet, key=lambda r: r["item_id"])
        with open(out / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
            writer.writeheader()
            writer.writerows(sheet)
    with open(out / "key.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["item_id", "set", "root", "subject", "predicate", "object", "unit", "stratum",
                         "mention_rule", "in_original_gt"])
        overlap_ids = {r["item_id"] for r in both}
        calib_ids = {r["item_id"] for r in calib}
        for r, inst in zip(rows, chosen):
            group = "calibration" if r["item_id"] in calib_ids else "overlap" if r["item_id"] in overlap_ids else "single"
            writer.writerow([r["item_id"], group, inst["root"], inst["subject"], inst["predicate"], inst["object"],
                             inst["unit"], "/".join(stratum(inst)), inst["mention_rule"], inst["in_original_gt"]])
    counts = defaultdict(int)
    for inst in chosen:
        counts["/".join(stratum(inst))] += 1
    summary = {"instances_in_run": len(instances), "sampled": len(chosen), "calibration": len(calib),
               "overlap": len(both), "single_A": len(rest[::2]), "single_B": len(rest[1::2]),
               "per_stratum": dict(sorted(counts.items())), "seed": seed}
    (out / "sample.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


# ---- after labelling: final labels, agreement, Phase 1 figures -------------------------------------------------------
#     relief gold report --gold-dir relief/pilot/gold-pilot-r1r4-v4 --instances <run>/instances.jsonl
# writes <gold-dir>/gold_labels.csv (one final label per item) and prints the report (also as gold_report.json).

LABELS = {"yes", "no"}
REASONS = {"wrong_entity", "wrong_relation", "wrong_direction", "not_stated", "not_about_root"}


def _sheet(path: Path) -> dict[str, dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["item_id"]: {k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)}


def final_labels(gold_dir: Path) -> tuple[dict[str, dict], list[str]]:
    """item_id -> {label, reason, source}. source: calibration (joint), A / B (one annotator), agreed (both, same
    label; B's reason if A gave none), adjudicated (both, different labels; adjudication.csv decides)."""
    key = _sheet(gold_dir / "key.csv")
    calib, a, b = (_sheet(gold_dir / f"{n}.csv") for n in ("calibration", "annotator_A", "annotator_B"))
    adjudication = _sheet(gold_dir / "adjudication.csv") if (gold_dir / "adjudication.csv").exists() else {}
    out, problems = {}, []

    def pick(item, row, source, label_col="label", reason_col="reason"):
        label, reason = row[label_col].lower(), row[reason_col]
        if label not in LABELS or (label == "no" and reason not in REASONS) or (label == "yes" and reason):
            problems.append(f"{item} ({source}): label {label!r}, reason {reason!r}")
        out[item] = {"label": label, "reason": reason, "source": source}

    for item in key:
        if item in calib:
            pick(item, calib[item], "calibration")
        elif item in a and item in b:
            if a[item]["label"].lower() == b[item]["label"].lower():
                pick(item, a[item] if a[item]["reason"] or a[item]["label"].lower() == "yes" else b[item], "agreed")
            elif item in adjudication:
                pick(item, adjudication[item], "adjudicated", "final_label", "final_reason")
            else:
                problems.append(f"{item}: A and B disagree and adjudication.csv has no decision")
        elif item in a or item in b:
            pick(item, a.get(item) or b[item], "A" if item in a else "B")
        else:
            problems.append(f"{item}: no label in any sheet")
    return out, problems


def agreement(gold_dir: Path) -> dict:
    """Cohen's kappa on the independent overlap labels (before adjudication)."""
    a, b = _sheet(gold_dir / "annotator_A.csv"), _sheet(gold_dir / "annotator_B.csv")
    both = sorted(set(a) & set(b))
    pairs = [(a[i]["label"].lower(), b[i]["label"].lower()) for i in both]
    n = len(pairs)
    observed = sum(x == y for x, y in pairs) / n
    expected = sum(sum(x == k for x, _ in pairs) * sum(y == k for _, y in pairs) for k in LABELS) / n / n
    no_both = [i for i in both if a[i]["label"].lower() == b[i]["label"].lower() == "no"]
    return {"items": n, "agreement": round(observed, 4), "kappa": round((observed - expected) / (1 - expected), 4),
            "disagreements": sum(x != y for x, y in pairs),
            "same_reason_when_both_no": f"{sum(a[i]['reason'] == b[i]['reason'] for i in no_both)}/{len(no_both)}"}


def weighted_rate(rows: list[dict], population: dict, include, hit) -> float | None:
    """Population estimate of P(hit | include): each sampled item stands for N_stratum / n_stratum instances."""
    n = defaultdict(int)
    for r in rows:
        n[r["stratum"]] += 1
    num = den = 0.0
    for r in rows:
        if include(r):
            w = population[r["stratum"]] / n[r["stratum"]]
            den += w
            num += w * bool(hit(r))
    return num / den if den else None


def phase1_figures(rows: list[dict], population: dict, iterations: int = 2000, seed: int = 2026) -> dict:
    """Instance-level estimates for the whole run, with stratified bootstrap 95% intervals.
    rows: {stratum, label, reason, in_original_gt (bool), found_by}."""
    yes = lambda r: r["label"] == "yes"
    measures = {
        "expressed_share": (lambda r: True, yes),
        "original_gt_precision": (lambda r: r["in_original_gt"], yes),
        "original_gt_recall": (yes, lambda r: r["in_original_gt"]),
        "wrong_entity_share_link": (lambda r: r["found_by"] == "link", lambda r: r["reason"] == "wrong_entity"),
        "wrong_entity_share_unlinked": (lambda r: r["found_by"] != "link", lambda r: r["reason"] == "wrong_entity"),
    }
    def gain(rs):
        """expressed instances outside the original GT per expressed instance inside it"""
        in_gt = weighted_rate(rs, population, yes, lambda r: r["in_original_gt"])
        return (1 - in_gt) / in_gt if in_gt else None

    rng = random.Random(seed)
    by_stratum = defaultdict(list)
    for r in rows:
        by_stratum[r["stratum"]].append(r)
    draws = defaultdict(list)
    for _ in range(iterations):
        boot = [rng.choice(group) for group in by_stratum.values() for _ in group]
        for name, (inc, hit) in measures.items():
            value = weighted_rate(boot, population, inc, hit)
            if value is not None:
                draws[name].append(value)
        draws["recall_gain"].append(gain(boot))
    out = {}
    for name in list(measures) + ["recall_gain"]:
        point = gain(rows) if name == "recall_gain" else weighted_rate(rows, population, *measures[name])
        values = sorted(v for v in draws[name] if v is not None)
        out[name] = {"estimate": round(point, 4) if point is not None else None,
                     "ci95": [round(values[int(0.025 * len(values))], 4), round(values[int(0.975 * len(values)) - 1], 4)]
                     if values else None}
    return out


def report(gold_dir: Path, instances: list[dict]) -> dict:
    labels, problems = final_labels(gold_dir)
    if problems:
        return {"written": False, "problems": problems}
    key = _sheet(gold_dir / "key.csv")
    with open(gold_dir / "gold_labels.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["item_id", "label", "reason", "source"])
        for item in sorted(labels):
            writer.writerow([item, labels[item]["label"], labels[item]["reason"], labels[item]["source"]])
    population = defaultdict(int)
    for inst in instances:
        population["/".join(stratum(inst))] += 1
    rows = [{"stratum": key[i]["stratum"], "label": l["label"], "reason": l["reason"],
             "in_original_gt": key[i]["in_original_gt"] == "True", "found_by": key[i]["stratum"].split("/")[1]}
            for i, l in labels.items()]
    reasons = defaultdict(int)
    for r in rows:
        reasons[r["reason"] or "yes"] += 1
    per_stratum = {s: {"items": sum(r["stratum"] == s for r in rows), "population": population[s],
                       "yes_share": round(sum(r["stratum"] == s and r["label"] == "yes" for r in rows) /
                                          max(1, sum(r["stratum"] == s for r in rows)), 3)}
                   for s in sorted(population)}
    sources = defaultdict(int)
    for label in labels.values():
        sources[label["source"]] += 1
    result = {"written": True, "items": len(labels), "sources": dict(sorted(sources.items())),
              "labels_in_sample": dict(sorted(reasons.items())), "agreement": agreement(gold_dir),
              "population_instances": len(instances), "estimates": phase1_figures(rows, population),
              "per_stratum": per_stratum}
    (gold_dir / "gold_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
