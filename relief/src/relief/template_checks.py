"""Template checks (A5, part 2: NLI) and the usage-weighted review sheet (A8).

    relief templates check --bank /runs/bank/<name> [--usage-run RUN]
    relief templates review-sheet --bank /runs/bank/<name> --usage-run RUN [--coverage 0.99]

Direction check: premise = the generic sentence of a real example triple ("Elvis Presley's place of birth is
Tupelo."); a template must be entailed by it (P >= ENTAIL) and must not score higher when subject and object are
swapped (it would then read the property backwards). Symmetric properties (symmetric_share >= SYMMETRIC) skip the swap
comparison. Decision 2026-12-03: no required margin; the NLI model barely reacts to argument order (smoke test: a 0.3
margin rejected 52 of 107 templates, mostly correct ones, e.g. "{subject} won the {object}." 0.998 vs 0.997 swapped).
Agreement check: on real evidence from the usage run (R5 premises), each template's yes/no (P >= ENTAIL) must equal
the majority of its direction's templates on >= AGREEMENT of the instances (only with >= MIN_INSTANCES instances).
A template that fails any check is not used; a (property, direction) without a passing template uses the generic one.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from relief.templates import BANK_COLUMNS, DIRECTIONS, generic_template, load_properties

ENTAIL = 0.5
SYMMETRIC = 0.5
AGREEMENT = 0.7
MIN_INSTANCES = 5
PER_DIRECTION = 20            # real instances scored per (property, direction)
CHECK_COLUMNS = ["p_true", "p_swapped", "direction_ok", "instances_scored", "agreement", "agreement_ok", "usable"]


def direction_ok(p_true: float, p_swapped: float, symmetric: bool = False) -> bool:
    """Entailed by the definition premise, and not read backwards (swapped no better than as written)."""
    return p_true >= ENTAIL and (symmetric or p_true >= p_swapped)


def fill(template: str, subject: str, obj: str) -> str:
    return template.replace("{subject}", subject).replace("{object}", obj)


def premise_for(instance: dict, root_label: str) -> str:
    """R5 premise: prose "{root}: {previous sentence} {sentence}", infobox "{root}'s {field}: {value}."."""
    if instance["evidence_type"] == "infobox":
        return f"{root_label}'s {instance['evidence'].rstrip('.')}."
    return f"{root_label}: {(instance['context'] + ' ' + instance['evidence']).strip()}"


def hypothesis_for(template: str, instance: dict, root_label: str) -> str:
    """The root by its label, the other end by the surface form found in the text (R5)."""
    if instance["root_is_subject"]:
        return fill(template, root_label, instance["mention"])
    return fill(template, instance["mention"], root_label)


def agreement_shares(decisions: dict[str, list[bool]]) -> dict[str, float]:
    """template -> share of instances where its decision equals the majority of all templates (ties: yes)."""
    if not decisions:
        return {}
    n = len(next(iter(decisions.values())))
    majority = [sum(d[i] for d in decisions.values()) * 2 >= len(decisions) for i in range(n)]
    return {t: sum(d[i] == majority[i] for i in range(n)) / n for t, d in decisions.items()}


def read_bank(bank: Path) -> list[dict]:
    with open(bank / "bank.tsv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def check(pg, scorer, bank: Path, instances: list[dict] | None) -> dict:
    rows = read_bank(bank)
    pids = sorted({r["property_id"] for r in rows})
    props = {p.pid: p for p in load_properties(pg, pids)}
    with pg.cursor() as cursor:
        cursor.execute("SELECT property_id, symmetric_share FROM relief_properties WHERE property_id = ANY(%s)", (pids,))
        symmetric = {p: (s or 0) >= SYMMETRIC for p, s in cursor.fetchall()}

    # direction check on the property's own examples
    pairs, keys = [], []
    for i, row in enumerate(rows):
        prop = props.get(row["property_id"])
        for s, o in (prop.examples if prop else []):
            premise = fill(generic_template(prop.label), s, o)
            pairs += [(premise, fill(row["template"], s, o)), (premise, fill(row["template"], o, s))]
            keys += [(i, "true"), (i, "swapped")]
    sums = defaultdict(list)
    for key, (p_entail, _, _) in zip(keys, scorer.score(pairs)):
        sums[key].append(p_entail)
    for i, row in enumerate(rows):
        p_true = sum(sums[(i, "true")]) / len(sums[(i, "true")]) if sums[(i, "true")] else None
        p_swap = sum(sums[(i, "swapped")]) / len(sums[(i, "swapped")]) if sums[(i, "swapped")] else None
        row["p_true"] = "" if p_true is None else round(p_true, 3)
        row["p_swapped"] = "" if p_swap is None else round(p_swap, 3)
        if p_true is None:
            row["direction_ok"] = "n/a"
        else:
            row["direction_ok"] = direction_ok(p_true, p_swap, symmetric.get(row["property_id"], False))

    # agreement check on real evidence
    for row in rows:
        row["instances_scored"], row["agreement"], row["agreement_ok"] = 0, "", "n/a"
    if instances:
        labels = {}
        with pg.cursor() as cursor:
            cursor.execute("SELECT name, label FROM subjects WHERE name = ANY(%s)",
                           (sorted({i["root"] for i in instances}),))
            labels = dict(cursor.fetchall())
        by_key = defaultdict(list)
        for inst in sorted(instances, key=lambda x: (x["root"], x["unit"], x["subject"], x["object"])):
            by_key[(inst["predicate"], "forward" if inst["root_is_subject"] else "inverse")].append(inst)
        candidates = defaultdict(list)
        for i, row in enumerate(rows):
            if row["source"] == "generated" and row["format_ok"] == "True":
                candidates[(row["property_id"], row["direction"])].append(i)
        pairs, keys = [], []
        for key, idx in candidates.items():
            sample = by_key.get(key, [])[:PER_DIRECTION]
            if len(sample) < MIN_INSTANCES or len(idx) < 2:
                continue
            for n, inst in enumerate(sample):
                root = labels.get(inst["root"]) or inst["root"]
                for i in idx:
                    pairs.append((premise_for(inst, root), hypothesis_for(rows[i]["template"], inst, root)))
                    keys.append((key, i, n))
        decisions = defaultdict(lambda: defaultdict(dict))
        for (key, i, n), (p_entail, _, _) in zip(keys, scorer.score(pairs)):
            decisions[key][i][n] = p_entail >= ENTAIL
        for key, per_template in decisions.items():
            ordered = {i: [d[n] for n in sorted(d)] for i, d in per_template.items()}
            for i, share in agreement_shares(ordered).items():
                rows[i]["instances_scored"] = len(ordered[i])
                rows[i]["agreement"] = round(share, 3)
                rows[i]["agreement_ok"] = share >= AGREEMENT

    for row in rows:
        ok = row["format_ok"] == "True" and row["direction_ok"] in (True, "n/a") and row["agreement_ok"] in (True, "n/a")
        row["usable"] = ok if row["source"] == "generated" else True
    with open(bank / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BANK_COLUMNS + CHECK_COLUMNS, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    generated = [r for r in rows if r["source"] == "generated"]
    summary = {"nli_model": scorer.name, "nli_revision": scorer.revision, "templates": len(generated),
               "usable": sum(r["usable"] is True for r in generated),
               "failed": dict(Counter(("format" if r["format_ok"] != "True" else
                                       "direction" if r["direction_ok"] is False else "agreement")
                                      for r in generated if r["usable"] is not True)),
               "with_agreement_check": sum(r["agreement_ok"] != "n/a" for r in generated),
               "directions_without_usable_template": sum(
                   1 for p in pids for d in DIRECTIONS
                   if not any(r["usable"] is True and r["property_id"] == p and r["direction"] == d for r in generated))}
    manifest_path = bank / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["checks"] = summary | {"thresholds": {"entail": ENTAIL, "direction": "p_true >= p_swapped",
                                                   "symmetric": SYMMETRIC, "agreement": AGREEMENT,
                                                   "min_instances": MIN_INSTANCES}}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return summary


FLAG_LOW, FLAG_HIGH, FLAG_MIN = 0.05, 0.95, 50          # reviewed rows that accept (almost) nothing or everything


def acceptance(pairs: list[dict], instances: list[dict], tau: float) -> dict:
    """(property, direction) -> (instances, share accepted at tau) with the run's reviewed template set."""
    from relief.evaluate import instance_scores, norm_unit

    scored, counts = instance_scores(pairs), defaultdict(lambda: [0, 0])
    for i in instances:
        values = scored.get((i["root"], i["subject"], i["predicate"], i["object"], norm_unit(i["unit"])), {}).get("reviewed")
        if values:
            cell = counts[(i["predicate"], "forward" if i["root_is_subject"] else "inverse")]
            cell[0] += 1
            cell[1] += sum(v[0] for v in values) / len(values) >= tau
    return {key: (n, accepted / n) for key, (n, accepted) in counts.items()}


def flagged_rows(accepted: dict) -> set:
    return {key for key, (n, share) in accepted.items() if n >= FLAG_MIN and not FLAG_LOW < share < FLAG_HIGH}


def rows_for_sheet(usage: Counter, reviewed: set, flagged: set, coverage: float) -> tuple[list, int]:
    """Rows to put before the reviewer, most used first: every unreviewed row until reviewed rows would cover
    `coverage` of the instances, and reviewed rows that are flagged for a second look."""
    total, covered = sum(usage.values()) or 1, sum(n for key, n in usage.items() if key in reviewed)
    chosen = []
    for key, n in usage.most_common():
        if key in reviewed:
            if key in flagged:
                chosen.append(key)
        elif covered / total < coverage:
            covered += n
            chosen.append(key)
    return chosen, covered


def _has_decisions(path: Path) -> bool:
    from relief.review import _read_csv

    return path.exists() and any(row.get("decision") for row in _read_csv(path))


def review_sheet(pg, bank: Path, usage: Counter, coverage: float = 0.99, accepted: dict | None = None) -> dict:
    """review_sheet.csv: the rows still to review (rows_for_sheet). With `accepted` (from a scored run) reviewed rows
    that accept almost nothing or everything are added without saying why, and acceptance.csv lists every row's
    share. That file is not for the people who label the gold set: they must not know what RELIEF accepts."""
    from relief.review import reviewed_rows

    if _has_decisions(bank / "review_sheet.csv"):
        raise FileExistsError(f"{bank / 'review_sheet.csv'} already has decisions; it is not overwritten")
    rows = read_bank(bank)
    reviewed, flagged = reviewed_rows(rows), flagged_rows(accepted or {})
    chosen, covered = rows_for_sheet(usage, reviewed, flagged, coverage)
    props = {p.pid: p for p in load_properties(pg, sorted({r["property_id"] for r in rows}))}
    total = sum(usage.values()) or 1
    out, running = [], sum(n for key, n in usage.items() if key in reviewed)
    for pid, direction in chosen:
        n, again = usage[(pid, direction)], (pid, direction) in reviewed
        running += 0 if again else n
        prop = props.get(pid)
        mine = [r for r in rows if r["property_id"] == pid and r["direction"] == direction
                and r["source"] in (("generated", "reviewed") if again else ("generated",))]
        out.append({
            "property_id": pid, "label": prop.label if prop else "", "description": prop.description if prop else "",
            "direction": direction, "instances": n, "cumulative_share": round(running / total, 4),
            "usable_templates": " | ".join(r["template"] for r in mine if r["usable"] == "True"),
            "rejected_templates": " | ".join(f"{r['template']} [{r['format_issue'] or 'nli'}]" for r in mine
                                             if r["usable"] != "True"),
            "generic": generic_template(prop.label) if prop else "",
            "examples": "; ".join(f"{s} -> {o}" for s, o in (prop.examples if prop else [])[:3]),
            "decision": "", "corrected_templates": "", "note": ""})
    with open(bank / "review_sheet.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(out[0]) if out else ["property_id"])
        writer.writeheader()
        writer.writerows(out)
    if accepted:
        with open(bank / "acceptance.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["property_id", "label", "direction", "instances", "accepted_share", "reviewed", "flagged"])
            for (pid, direction), (n, share) in sorted(accepted.items(), key=lambda x: -x[1][0]):
                writer.writerow([pid, props[pid].label if pid in props else "", direction, n, round(share, 4),
                                 (pid, direction) in reviewed, (pid, direction) in flagged])
    return {"rows": len(out), "second_look": sum(key in reviewed for key in chosen),
            "properties": len({r["property_id"] for r in out}),
            "coverage": round(covered / total, 4), "instances_total": total}
