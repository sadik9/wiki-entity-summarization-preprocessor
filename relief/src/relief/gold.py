"""Gold-set sampling: stratified annotation sheets from a `relief extract` run (see docs/annotation-guidelines-explained.md).

    relief gold sample --run-id pilot-r1r4-v3 --n 1000 --overlap 300 --calibration 30

Writes <run>/gold/: calibration.csv (both annotators), annotator_A.csv, annotator_B.csv, key.csv (hidden from
annotators: strata, original-GT flag, QIDs), and sample.json (counts per stratum).
"""
from __future__ import annotations

import csv
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from relief.csvio import read_csv

SHEET_COLUMNS = ["item_id", "root_label", "subject_label", "predicate_label", "object_label", "predicate_description",
                 "subject_description", "object_description", "evidence_type", "evidence", "context", "mention", "found_by", "wikipedia_url",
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


def _text(value: str | None) -> str:
    """Wikidata descriptions as the database has them: some are still wrapped in CSV quotes ("…""x""…"), a few have
    UTF-8 characters read as Latin-1."""
    def repair(match):
        try:
            return match[0].encode("latin-1").decode("utf-8")
        except UnicodeDecodeError:
            return match[0]
    text = re.sub(r"[\xc2-\xf4][\x80-\xbf]+", repair, (value or "").strip())
    if len(text) > 1 and text[0] == text[-1] == '"' and '""' in text[1:-1]:
        text = text[1:-1].replace('""', '"')
    return text


def write_sheets(run_dir: Path, instances: list[dict], labels: dict, predicates: dict, pages: dict,
                 descriptions: dict | None = None, n: int = 1000, overlap: int = 300, calibration: int = 30,
                 minimum: int = 30, seed: int = 2026) -> dict:
    out = run_dir / "gold"
    if any(r["label"] for name in ("calibration", "annotator_A", "annotator_B") if (out / f"{name}.csv").exists()
           for r in _sheet(out / f"{name}.csv").values()):
        raise FileExistsError(f"the sheets in {out} already have labels; they are not overwritten")
    chosen = sample(instances, n + calibration, minimum, seed)
    out.mkdir(parents=True, exist_ok=True)

    def row(i: int, inst: dict) -> dict:
        p_label, p_desc = predicates.get(inst["predicate"], (inst["predicate"], ""))
        return {"item_id": f"G{i:04d}", "root_label": labels.get(inst["root"], inst["root"]),
                "subject_label": labels.get(inst["subject"], inst["subject"]), "predicate_label": p_label,
                "object_label": labels.get(inst["object"], inst["object"]), "predicate_description": _text(p_desc),
                "subject_description": _text((descriptions or {}).get(inst["subject"])),
                "object_description": _text((descriptions or {}).get(inst["object"])),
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

LABELS = {"yes", "no", "unsure"}          # unsure: left out of every figure and of τ, but counted (guidelines §16.3)
REASONS = {"wrong_entity", "wrong_relation", "wrong_direction", "not_stated", "not_about_root"}


def _sheet(path: Path) -> dict[str, dict]:
    return {r["item_id"]: r for r in read_csv(path)}


def final_labels(gold_dir: Path) -> tuple[dict[str, dict], list[str]]:
    """item_id -> {label, reason, source}. source: calibration (joint), A / B (one annotator), agreed (both, same
    label; B's reason if A gave none), adjudicated (adjudication.csv decides: needed when both labels differ, allowed
    for any item, e.g. to settle an `unsure`). An item without a label yet is left out, so labelling can stop early."""
    key = _sheet(gold_dir / "key.csv")
    calib, a, b = (_sheet(gold_dir / f"{n}.csv") for n in ("calibration", "annotator_A", "annotator_B"))
    adjudication = _sheet(gold_dir / "adjudication.csv") if (gold_dir / "adjudication.csv").exists() else {}
    out, problems = {}, []

    def pick(item, row, source, label_col="label", reason_col="reason"):
        label, reason = row[label_col].lower(), row[reason_col]
        if not label:
            return
        if label not in LABELS or (label == "no" and reason not in REASONS) or (label != "no" and reason):
            problems.append(f"{item} ({source}): label {label!r}, reason {reason!r}")
        out[item] = {"label": label, "reason": reason, "source": source}

    for item in key:
        if item in adjudication:
            pick(item, adjudication[item], "adjudicated", "final_label", "final_reason")
        elif item in calib:
            pick(item, calib[item], "calibration")
        elif item in a and item in b:
            if not a[item]["label"] or not b[item]["label"]:
                continue
            if a[item]["label"].lower() == b[item]["label"].lower():
                pick(item, a[item] if a[item]["reason"] or a[item]["label"].lower() == "yes" else b[item], "agreed")
            else:
                problems.append(f"{item}: A and B disagree and adjudication.csv has no decision")
        elif item in a or item in b:
            pick(item, a.get(item) or b[item], "A" if item in a else "B")
        else:
            problems.append(f"{item}: no label in any sheet")
    return out, problems


KAPPA_MIN, UNSURE_MAX = 0.80, 0.05         # level 3 of a seed set (plan, Phase 7)


def agreement(gold_dir: Path, group: str | None = None) -> dict | None:
    """Cohen's kappa over yes / no / unsure on the independent overlap labels (before adjudication), and the share of
    these items at least one annotator marked unsure. None without an overlap (one annotator). group: only the items of
    this `set` in key.csv, e.g. overlap_2, the fresh items of a second round."""
    a, b = _sheet(gold_dir / "annotator_A.csv"), _sheet(gold_dir / "annotator_B.csv")
    key = _sheet(gold_dir / "key.csv") if group else {}
    both = sorted(i for i in set(a) & set(b) if a[i]["label"] and b[i]["label"]
                  and (group is None or key[i]["set"] == group))
    if not both:
        return None
    pairs = [(a[i]["label"].lower(), b[i]["label"].lower()) for i in both]
    wrong = [f"{i} {x!r}" for i, pair in zip(both, pairs) for x in pair if x not in LABELS]
    if wrong:
        raise ValueError(f"labels must be yes, no or unsure: {', '.join(wrong)}")
    n = len(pairs)
    observed = sum(x == y for x, y in pairs) / n
    expected = sum(sum(x == k for x, _ in pairs) * sum(y == k for _, y in pairs) for k in LABELS) / n / n
    kappa = (observed - expected) / (1 - expected) if expected < 1 else 1.0
    unsure = sum("unsure" in pair for pair in pairs) / n
    no_both = [i for i in both if a[i]["label"].lower() == b[i]["label"].lower() == "no"]
    return {"items": n, "agreement": round(observed, 4), "kappa": round(kappa, 4),
            "unsure_share": round(unsure, 4), "passes": kappa >= KAPPA_MIN and unsure <= UNSURE_MAX,
            "disagreements": sum(x != y for x, y in pairs),
            "same_reason_when_both_no": f"{sum(a[i]['reason'] == b[i]['reason'] for i in no_both)}/{len(no_both)}"}


def agreement_rounds(gold_dir: Path) -> dict:
    """Agreement per overlap round; the last round decides level 3."""
    groups = sorted({r["set"] for r in _sheet(gold_dir / "key.csv").values() if r["set"].startswith("overlap")})
    return {g: agreement(gold_dir, g) for g in groups}


def extend_overlap(gold_dir: Path, n: int = 150) -> dict:
    """A second agreement round after the labelling rules were changed: the next n split items nobody has labelled yet
    go into both sheets. Labelling the first overlap again would only show that both remember the discussion."""
    names = ("annotator_A", "annotator_B")
    sheets, key = {name: _sheet(gold_dir / f"{name}.csv") for name in names}, _sheet(gold_dir / "key.csv")
    free = sorted(i for i, r in key.items() if r["set"] == "single"
                  and not any(sheet.get(i, {}).get("label") for sheet in sheets.values()))[:n]
    if len(free) < n:
        raise ValueError(f"only {len(free)} unlabelled split items left, {n} wanted")
    group = f"overlap_{1 + len({r['set'] for r in key.values() if r['set'].startswith('overlap')})}"
    for i in free:
        row = next(sheet[i] for sheet in sheets.values() if i in sheet)
        for sheet in sheets.values():
            sheet.setdefault(i, dict(row))
        key[i]["set"] = group
    for name, rows, encoding in [(n_, sheets[n_], "utf-8-sig") for n_ in names] + [("key", key, "utf-8")]:
        ordered = [rows[i] for i in sorted(rows)]
        with open(gold_dir / f"{name}.csv", "w", encoding=encoding, newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(ordered[0]))
            writer.writeheader()
            writer.writerows(ordered)
    return {"round": group, "items": len(free), "first": free[0], "last": free[-1]}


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
    first, rounds = agreement(gold_dir, "overlap"), agreement_rounds(gold_dir)      # before writing: refuses wrong labels
    key = _sheet(gold_dir / "key.csv")
    with open(gold_dir / "gold_labels.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["item_id", "label", "reason", "source"])
        for item in sorted(labels):
            writer.writerow([item, labels[item]["label"], labels[item]["reason"], labels[item]["source"]])
    population = defaultdict(int)
    for inst in instances:
        population["/".join(stratum(inst))] += 1
    settled = {i: l for i, l in labels.items() if l["label"] != "unsure"}
    rows = [{"stratum": key[i]["stratum"], "label": l["label"], "reason": l["reason"],
             "in_original_gt": key[i]["in_original_gt"] == "True", "found_by": key[i]["stratum"].split("/")[1]}
            for i, l in settled.items()]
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
    result = {"written": True, "items": len(labels), "unsure_left_out": len(labels) - len(settled),
              "not_labelled_yet": len(key) - len(labels), "sources": dict(sorted(sources.items())),
              "labels_in_sample": dict(sorted(reasons.items())), "agreement": first,
              "agreement_rounds": rounds,
              "population_instances": len(instances), "estimates": phase1_figures(rows, population),
              "per_stratum": per_stratum}
    (gold_dir / "gold_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
