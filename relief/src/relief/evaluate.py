"""R7 on the gold set: choose τ on a dev split, report on the test split (decisions 2026-12-08 and 2026-12-21).

    relief evaluate --gold-dir DIR --instances <run>/instances.jsonl --scores <run>/scores/roberta_full-v1/pairs.jsonl
                    [--scores ...] --out DIR [--tau 0.63] [--precision-target 0.90] [--min-recall 0.50] [--final]

The τ rule (the same for every seed set): on the dev part, the τ with the highest recall at precision >= the target.
It only counts with recall >= --min-recall, because with many wrong candidates the target is easily "reached" by
keeping almost nothing. Without such a τ, the closest one is taken (pick_tau) and marked reached = False. --tau tests thresholds that were fixed beforehand.

Without --final the test part (40%) isn't used or shown. Open it once, when everything is decided.

Settings compared (every combination the scores contain):
    model + bank  one per --scores file
    templates     reviewed | reviewed_present (past-tense templates added by the review removed) | generated | generic
    aggregation   max | mean of P(entailment) over the instance's templates
    guard         none | 0.5 (reject when the mean P(contradiction) over the templates is >= 0.5)
The ground truth uses PRIMARY = reviewed, mean, no guard; the detailed files below are about that setting, or
about --setting if another one was chosen on the dev part. The --tau rows and verdicts always use PRIMARY, and RoBERTa if
it is among the scores: a fixed τ only means something for the setting it was calibrated with.
Precision and recall are population estimates: each gold item counts for N_stratum / n_stratum instances of the run.
The split (60/40, stratified, random-number seed 2026) covers every sampled item, is written once to
<gold-dir>/split.csv and reused. Items labelled `unsure`, not labelled yet, or without an instance in the run are left
out and counted.

Written to --out:
    summary.json          counts, best setting on dev, and with --final a verdict on each --tau
    settings.csv          every setting with its τ (test columns only with --final)
    steps.csv             per bank: each --tau and the rule's τ; precision and recall with 95% intervals, estimated
                          wrong and missed instances, and the unsure items left out / counted as no / as yes
    choices.csv           what other targets would give: τ, precision, recall per precision target and minimum recall
    curve.csv             precision and recall over τ
    groups.csv            by evidence type, link, topic, infobox yes/no, number of edges, relation, ...
    dev_errors.csv        wrong and missed dev items at the rule's τ, with evidence
    comparisons.csv       paired differences between settings, bank_comparison.csv: a bank minus the one given before it, at
                          each --tau (only with --final)
"""
from __future__ import annotations

import csv
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from relief.csvio import read_csv
from relief.gold import stratum

PRECISION_TARGET = 0.90
MIN_RECALL = 0.50                # the original WikES ground truth has recall 0.47
FLOORS = (0.0, 0.50, 0.60, 0.70, 0.75, 0.80, 0.90)
TARGETS = (0.80, 0.85, 0.90, 0.95)
CLOSE = 0.01                     # target not reached: τ this close to the best precision compete by recall
RECALL_TOLERANCE = 0.05          # a fixed τ may lose at most this much recall against the rule's τ
MAX_MISSING = 0.10               # more gold items without an instance than this: probably the wrong run
DEV_SHARE = 0.6
SEED = 2026
TAUS = [round(t / 100, 2) for t in range(1, 100)]
TEMPLATE_SETS = ["reviewed", "reviewed_present", "generated", "generic"]
AGGREGATIONS = ["max", "mean"]
GUARDS = [None, 0.5]
PRIMARY = ("reviewed", "mean", None)
PAST = re.compile(r"^\{(subject|object)\}('s \w+(?: \w+)*)? (was|were|had|did|\w+ed)\b")


def is_past(template: str) -> bool:
    """Past tense right after the leading placeholder: "{subject} played for", "{subject} was married to",
    "{subject}'s winner was". Listed for the user to confirm (past_tense_templates.txt)."""
    return bool(PAST.search(template))


def norm_unit(unit: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<!--.*?(-->|$)", "", unit, flags=re.S)).replace(" |", "|").strip()


def split(gold_dir: Path, key: dict) -> dict:
    """item_id -> dev | test; stratified, fixed once."""
    path = gold_dir / "split.csv"
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            return {r["item_id"]: r["split"] for r in csv.DictReader(f)}
    rng = random.Random(SEED)
    groups = defaultdict(list)
    for item in sorted(key):
        groups[key[item]["stratum"]].append(item)
    out = {}
    for s in sorted(groups):
        items = groups[s]
        rng.shuffle(items)
        cut = round(len(items) * DEV_SHARE)
        out.update({i: "dev" for i in items[:cut]})
        out.update({i: "test" for i in items[cut:]})
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["item_id", "split"])
        writer.writerows(sorted(out.items()))
    return out


def instance_scores(pairs: list[dict]) -> dict:
    """instance key -> template set -> list of (p_entail, p_contra); reviewed_present derived from reviewed."""
    out = defaultdict(lambda: defaultdict(list))
    for p in pairs:
        key = (p["root"], p["subject"], p["predicate"], p["object"], norm_unit(p["unit"]))
        for s in p["sets"]:
            out[key][s].append((p["p_entail"], p["p_contra"], p["template"]))
    for key, sets in out.items():
        # the tense rule's effect: drop only the past-tense templates the review added, not the generator's own
        # ("{object} directed {subject}" is past tense because directing is a finished act)
        generated = {x[2] for x in sets.get("generated", [])}
        present = [x for x in sets.get("reviewed", []) if not (is_past(x[2]) and x[2] not in generated)]
        sets["reviewed_present"] = present or sets.get("generic", [])
    return out


def decide(scores: list, aggregation: str, guard: float | None) -> tuple[float, float]:
    entail = [s[0] for s in scores]
    contra = sum(s[1] for s in scores) / len(scores)
    value = max(entail) if aggregation == "max" else sum(entail) / len(entail)
    return value, (contra if guard is not None and contra >= guard else -1.0)


def metrics(items: list[dict], tau: float, population: dict) -> dict:
    """Weighted precision, recall, F1 of "score >= τ and not guarded" against the gold label."""
    tp, fp, fn = weighted_counts(items, tau, population)
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else None
    return {"precision": p, "recall": r, "f1": f}


def weigh(items: list[dict], population: dict) -> list[dict]:
    """Each item with the number of instances it stands for: N_stratum / n_stratum over exactly these items. Needed
    before looking at a group of them: a group's own counts per stratum would give wrong weights."""
    n = defaultdict(int)
    for it in items:
        n[it["stratum"]] += 1
    return [{**it, "weight": population[it["stratum"]] / n[it["stratum"]]} for it in items]


def weighted_counts(items: list[dict], tau: float, population: dict) -> tuple[float, float, float]:
    """Estimated instances of the run that are accepted and right, accepted and wrong, missed."""
    if items and "weight" not in items[0]:
        items = weigh(items, population)
    tp = fp = fn = 0.0
    for it in items:
        w = it["weight"]
        predicted = it["score"] >= tau and it["guarded"] < 0
        if predicted and it["gold"]:
            tp += w
        elif predicted:
            fp += w
        elif it["gold"]:
            fn += w
    return tp, fp, fn


def curve(items: list[dict], population: dict) -> list[tuple]:
    """(τ, precision, recall) for the 0.01 grid and every distinct score, ascending τ; the same numbers as metrics()."""
    n = defaultdict(int)
    for it in items:
        n[it["stratum"]] += 1
    weight = lambda it: population[it["stratum"]] / n[it["stratum"]]
    positives = sum(weight(it) for it in items if it["gold"])
    ordered = sorted((it for it in items if it["guarded"] < 0), key=lambda it: -it["score"])
    points, tp, accepted, k = [], 0.0, 0.0, 0
    for tau in sorted(set(TAUS) | {round(it["score"], 6) for it in items}, reverse=True):
        while k < len(ordered) and ordered[k]["score"] >= tau:
            w = weight(ordered[k])
            accepted += w
            tp += w if ordered[k]["gold"] else 0
            k += 1
        if accepted and positives:
            points.append((tau, tp / accepted, tp / positives))
    return points[::-1]


def choose_tau(items: list[dict], population: dict, target: float = PRECISION_TARGET,
               min_recall: float = 0.0) -> float | None:
    """The τ with the highest recall at precision >= target, if that recall is at least min_recall."""
    best = None
    for tau, p, r in curve(items, population):
        if p >= target - 1e-12 and r >= min_recall and (best is None or r > best[1] + 1e-12):
            best = (tau, r)
    return best[0] if best else None


def pick_tau(items: list[dict], population: dict, target: float = PRECISION_TARGET,
             min_recall: float = MIN_RECALL) -> tuple[float | None, bool]:
    """(τ, target reached). Not reached: among the τ with recall >= min_recall, those within one point of the best
    precision, and of these the one with the highest recall (user, 2026-12-21): the very highest precision can cost a
    lot of recall for a difference that is only noise."""
    tau = choose_tau(items, population, target, min_recall)
    if tau is not None:
        return tau, True
    enough = [(r, p, tau) for tau, p, r in curve(items, population) if r >= min_recall]
    if not enough:
        return None, False
    best = max(p for _, p, _ in enough)
    return max(x for x in enough if x[1] >= best - CLOSE)[2], False


def bootstrap(items: list[dict], tau: float, population: dict, iterations: int = 1000) -> dict:
    rng = random.Random(SEED)
    groups = defaultdict(list)
    for it in items:
        groups[it["stratum"]].append(it)
    draws = defaultdict(list)
    for _ in range(iterations):
        sample = [rng.choice(g) for g in groups.values() for _ in g]
        for k, v in metrics(sample, tau, population).items():
            if v is not None:
                draws[k].append(v)
    return {k: [round(sorted(v)[int(0.025 * len(v))], 4), round(sorted(v)[int(0.975 * len(v)) - 1], 4)]
            for k, v in draws.items()}


def paired_difference(a: list[dict], b: list[dict], tau_a: float, tau_b: float, population: dict,
                      iterations: int = 1000) -> dict:
    """Test-split difference A - B (precision, recall, F1), each at its own dev τ, on the same bootstrap samples.
    a and b hold the same items in the same order."""
    rng = random.Random(SEED)
    groups = defaultdict(list)
    for i, it in enumerate(a):
        groups[it["stratum"]].append(i)
    point = {k: (metrics(a, tau_a, population)[k] or 0) - (metrics(b, tau_b, population)[k] or 0)
             for k in ("precision", "recall", "f1")}
    draws = defaultdict(list)
    for _ in range(iterations):
        idx = [rng.choice(g) for g in groups.values() for _ in g]
        ma, mb = metrics([a[i] for i in idx], tau_a, population), metrics([b[i] for i in idx], tau_b, population)
        for k in point:
            if ma[k] is not None and mb[k] is not None:
                draws[k].append(ma[k] - mb[k])
    out = {}
    for k, v in point.items():
        d = sorted(draws[k])
        out[k] = round(v, 4)
        out[f"{k}_ci95"] = [round(d[int(0.025 * len(d))], 4), round(d[int(0.975 * len(d)) - 1], 4)]
    return out


COMPARISONS = [  # (what is compared, setting A, setting B); settings as (model short name, templates, aggregation)
    ("past tense", ("deberta", "reviewed", "max"), ("deberta", "reviewed_present", "max")),
    ("past tense", ("roberta", "reviewed", "mean"), ("roberta", "reviewed_present", "mean")),
    ("review", ("deberta", "reviewed", "max"), ("deberta", "generated", "max")),
    ("review", ("roberta", "reviewed", "mean"), ("roberta", "generated", "mean")),
    ("generated vs generic", ("roberta", "generated", "mean"), ("roberta", "generic", "max")),
    ("max vs mean", ("deberta", "reviewed", "max"), ("deberta", "reviewed", "mean")),
    ("max vs mean", ("roberta", "reviewed", "max"), ("roberta", "reviewed", "mean")),
    ("model", ("deberta", "reviewed", "max"), ("roberta", "reviewed", "mean")),
]


def short(model: str) -> str:
    return "deberta" if "deberta" in model.lower() else "roberta"


def _write_csv(path: Path, rows: list[dict], columns: list[str] | None = None) -> None:
    columns = columns or list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _round(values: dict, prefix: str = "") -> dict:
    return {prefix + k: round(v, 4) if v is not None else None for k, v in values.items()}


def with_unsure(items: list[dict], unsure: str) -> list[dict]:
    """The unsure items left out, or counted as wrong (as_no) or right (as_yes)."""
    if unsure == "left_out":
        return [it for it in items if not it["unsure"]]
    return [{**it, "gold": unsure == "as_yes"} if it["unsure"] else it for it in items]


def _edge_band(n) -> str:
    if n is None:
        return "unknown"
    return next((name for limit, name in ((1_000, "< 1,000"), (10_000, "1,000-9,999"), (100_000, "10,000-99,999"))
                 if n < limit), ">= 100,000")


def item_groups(key_row: dict, root: dict, topic: str, inst: dict, wording: dict) -> dict:
    direction = "forward" if inst["root_is_subject"] else "inverse"
    evidence, link, multi, naming = key_row["stratum"].split("/")
    return {"evidence": evidence, "mention": link, "predicates": multi, "naming": naming, "topic": topic or "unknown",
            "infobox": "unknown" if not root else "yes" if root.get("infobox_fields") else "no",
            "relation": f"{inst['predicate']} {direction}: {wording.get(inst['predicate'], '')}".rstrip(": "),
            "edges": _edge_band(root.get("edges", root.get("candidates")) if root else None)}


def evaluate(gold_dir: Path, instances: list[dict], score_files: list[Path], out: Path,
             precision_target: float = PRECISION_TARGET, min_recall: float = MIN_RECALL, taus: tuple = (),
             final: bool = False, roots: dict | None = None, topics: dict | None = None,
             setting: tuple = PRIMARY) -> dict:
    key = {r["item_id"]: r for r in read_csv(gold_dir / "key.csv")}
    labels = {r["item_id"]: r["label"] for r in read_csv(gold_dir / "gold_labels.csv")}
    parts = split(gold_dir, key)
    roots, topics = roots or {}, topics or {}
    population, by_key = defaultdict(int), {}
    for inst in instances:
        population["/".join(stratum(inst))] += 1
        by_key[(inst["root"], inst["subject"], inst["predicate"], inst["object"], norm_unit(inst["unit"]))] = inst
    where = {i: (k["root"], k["subject"], k["predicate"], k["object"], norm_unit(k["unit"])) for i, k in key.items()}
    gone = sorted(i for i in labels if where[i] not in by_key)
    if len(gone) > MAX_MISSING * len(labels):
        raise ValueError(f"{len(gone)} of {len(labels)} gold items have no instance in this run, e.g. {gone[:5]}; "
                         f"is it the run the sample was drawn from?")
    used = [i for i in key if i in labels and i not in set(gone)]
    out.mkdir(parents=True, exist_ok=True)
    shown = ("dev", "test", "all") if final else ("dev",)
    rows, past_templates, test_items = [], set(), {}
    steps, choices, curves, groups, errors, primary, chosen, wording = [], [], [], [], [], {}, {}, {}
    fixed, fixed_rule = {}, {}                                          # the same two for PRIMARY

    for path in score_files:
        with open(path, encoding="utf-8") as f:
            pairs = [json.loads(line) for line in f]
        past_templates |= {p["template"] for p in pairs
                           if p["sets"] == ["reviewed"] and is_past(p["template"])}           # added by the review
        manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
        model, bank = manifest["model"], Path(manifest.get("bank") or "unknown").name
        scored = instance_scores(pairs)
        missing = [i for i in used if where[i] not in scored]
        if missing:
            raise ValueError(f"{path}: {len(missing)} gold items without scores, e.g. {missing[:5]}")
        # a run scored without --baseline-bank has no generated set, and then no meaningful reviewed_present either
        present = {name for i in used for name, values in scored[where[i]].items() if values}
        available = [t for t in TEMPLATE_SETS if t in present and (t != "reviewed_present" or "generated" in present)]
        for template_set in available:
            for aggregation in AGGREGATIONS:
                for guard in GUARDS:
                    items = {"dev": [], "test": []}
                    for item in used:
                        value, guarded = decide(scored[where[item]][template_set], aggregation, guard)
                        items[parts[item]].append({"item": item, "stratum": key[item]["stratum"], "score": value,
                                                   "gold": labels[item] == "yes", "unsure": labels[item] == "unsure",
                                                   "guarded": guarded})
                    settled = {part: with_unsure(x, "left_out") for part, x in items.items()}
                    tau, reached = pick_tau(settled["dev"], population, precision_target, min_recall)
                    row = {"model": model, "bank": bank, "templates": template_set, "aggregation": aggregation,
                           "guard": guard if guard is not None else "none", "tau": tau, "reached": reached}
                    if guard is None:
                        test_items[(short(model), bank, template_set, aggregation)] = (settled["test"], tau)
                    if tau is not None:
                        row |= _round(metrics(settled["dev"], tau, population), "dev_")
                        if final:
                            row |= _round(metrics(settled["test"], tau, population), "test_")
                            row |= {f"test_{k}_ci95": v
                                    for k, v in bootstrap(settled["test"], tau, population).items()}
                    rows.append(row)
                    if (template_set, aggregation, guard) == PRIMARY:
                        fixed[(short(model), bank)] = {**items, "all": items["dev"] + items["test"]}
                        fixed_rule[(short(model), bank)] = (tau, reached)
                    if (template_set, aggregation, guard) == setting:
                        primary[(short(model), bank)] = {**items, "all": items["dev"] + items["test"]}
                        chosen[(short(model), bank)] = (tau, reached)
        if (short(model), bank) not in primary:
            raise ValueError(f"{path}: no scores for the setting {'/'.join(str(x or 'none') for x in setting)}")
        for i in used:
            for _, _, template in scored[where[i]].get("generic", []):
                wording[where[i][2]] = template
        _errors(errors, primary[(short(model), bank)]["dev"], chosen[(short(model), bank)][0], short(model), bank,
                where, by_key, scored, setting[0])

    if any(name == "roberta" for name, _ in fixed):
        fixed = {k: v for k, v in fixed.items() if k[0] == "roberta"}
    for (name, bank), items in primary.items():
        base = {"model": name, "bank": bank}
        own_taus = taus if (name, bank) in fixed else ()
        source = {"rule": items, "fixed": fixed.get((name, bank))}
        names = {"rule": "/".join(str(x or "none") for x in setting), "fixed": "/".join(str(x or "none") for x in PRIMARY)}
        rule_tau, reached = chosen[(name, bank)]
        tested = [("fixed", t, None) for t in own_taus] + ([("rule", rule_tau, reached)] if rule_tau is not None else [])
        for part in shown:
            left_out = with_unsure(items[part], "left_out")
            curves += [{**base, "part": part, "tau": t, "precision": round(p, 4), "recall": round(r, 4)}
                       for t, p, r in curve(left_out, population)]
            for kind, tau, ok in tested:
                for unsure in ("left_out", "as_no", "as_yes"):
                    counted = with_unsure(source[kind][part], unsure)
                    m, ci = metrics(counted, tau, population), bootstrap(counted, tau, population)
                    _, wrong, missed = weighted_counts(counted, tau, population)
                    steps.append({**base, "setting": names[kind], "tau_kind": kind, "tau": tau, "reached": ok, "part": part, "unsure": unsure,
                                  "items": len(counted), "accepted": sum(i["score"] >= tau for i in counted),
                                  "precision": _round(m)["precision"], "precision_ci95": ci.get("precision"),
                                  "recall": _round(m)["recall"], "recall_ci95": ci.get("recall"),
                                  "wrong_instances": round(wrong), "missed_instances": round(missed)})
        dev, test = (with_unsure(items[p], "left_out") for p in ("dev", "test"))
        options = [(target, floor, *pick_tau(dev, population, target, floor))
                   for target in sorted({*TARGETS, precision_target}) for floor in sorted({*FLOORS, min_recall})]
        for target, floor, tau, ok in options + [(None, None, t, None) for t in own_taus]:
            if target is None:
                dev, test = (with_unsure(fixed[(name, bank)][p], "left_out") for p in ("dev", "test"))
            row = {**base, "precision_target": target if target is not None else "fixed τ", "min_recall": floor,
                   "ours": (target, floor) == (precision_target, min_recall), "tau": tau, "reached": ok}
            if tau is not None:
                row |= _round(metrics(dev, tau, population), "dev_") | (
                    _round(metrics(test, tau, population), "test_") if final else {})
            choices.append(row)
        part = "all" if final else "dev"
        of = {i["item"]: item_groups(key[i["item"]], roots.get(key[i["item"]]["root"], {}),
                                     topics.get(key[i["item"]]["root"], ""), by_key[where[i["item"]]], wording)
              for i in items["all"]}
        weighed = {kind: weigh(with_unsure(x[part], "left_out"), population) for kind, x in source.items() if x}
        for kind, tau, _ in tested:
            for group in ("evidence", "mention", "predicates", "naming", "topic", "infobox", "edges", "relation"):
                for value in sorted({of[i["item"]][group] for i in items[part]}):
                    some = [i for i in weighed[kind] if of[i["item"]][group] == value]
                    if some:
                        groups.append({**base, "tau_kind": kind, "tau": tau, "part": part, "group": group,
                                       "value": value, "items": len(some),
                                       "accepted": sum(i["score"] >= tau for i in some),
                                       **_round(metrics(some, tau, population))})

    ranked = sorted((r for r in rows if r["tau"] is not None), key=lambda r: (not r["reached"], -r["dev_recall"]))
    (out / "past_tense_templates.txt").write_text("\n".join(sorted(past_templates)) + "\n", encoding="utf-8")
    columns = ["model", "bank", "templates", "aggregation", "guard", "tau", "reached", "dev_precision", "dev_recall",
               "dev_f1"] + (["test_precision", "test_recall", "test_f1", "test_precision_ci95", "test_recall_ci95",
                             "test_f1_ci95"] if final else [])
    _write_csv(out / "settings.csv", ranked + [r for r in rows if r["tau"] is None], columns)
    for name, table in (("steps", steps), ("choices", choices), ("curve", curves), ("groups", groups),
                        ("dev_errors", errors)):
        _write_csv(out / f"{name}.csv", table)
    summary = {"gold_items": len(key), "used": sum(labels[i] != "unsure" for i in used),
               "unsure_left_out": sum(labels[i] == "unsure" for i in used),
               "not_labelled_yet": len(key) - len(labels), "without_instance": gone,
               "dev": sum(parts[i] == "dev" and labels[i] != "unsure" for i in used),
               "test": sum(parts[i] == "test" and labels[i] != "unsure" for i in used), "final": final,
               "precision_target": precision_target, "min_recall": min_recall,
               "setting": "/".join(str(x or "none") for x in setting), "settings": len(rows),
               "not_reached": sum(not r["reached"] for r in rows), "past_tense_templates": len(past_templates),
               "best_on_dev": ranked[0] if ranked else None,
               "primary": [{"model": m, "bank": b, "tau": t, "reached": ok} for (m, b), (t, ok) in chosen.items()]}
    if final:
        _final_comparisons(out, test_items, fixed, taus, population)
        summary["fixed_tau"] = [
            verdict(name, bank, tau, *fixed_rule[(name, bank)], with_unsure(items["all"], "left_out"), population,
                    precision_target) for (name, bank), items in fixed.items() for tau in taus]
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def _errors(errors, dev, tau, model, bank, where, by_key, scored, template_set) -> None:
    for it in dev:
        accepted = tau is not None and it["score"] >= tau
        if it["unsure"] or accepted == it["gold"]:
            continue
        inst = by_key[where[it["item"]]]
        errors.append({"model": model, "bank": bank, "item_id": it["item"], "error": "wrong" if accepted else "missed",
                       "score": round(it["score"], 4), "tau": tau, "root": inst["root"], "subject": inst["subject"],
                       "predicate": inst["predicate"], "object": inst["object"],
                       "direction": "forward" if inst["root_is_subject"] else "inverse", "mention": inst["mention"],
                       "found_by": inst["mention_source"], "evidence": inst["evidence"], "context": inst["context"],
                       "templates": " | ".join(f"{t} [{e:.2f}]" for e, _, t in scored[where[it["item"]]][template_set])})


def verdict(model, bank, tau, rule_tau, rule_reached, items, population, target) -> dict:
    """Does a τ fixed beforehand hold on these labels? (user, 2026-12-21)
        holds        precision is at least the target, and it finds nearly as many facts as the rule's τ
        not refuted  precision is below the target, but the target lies inside its 95% interval: too few labels to tell
        fails        the whole interval lies below the target, or it misses many more facts than the rule's τ
    With fewer labels the interval is wider, so "not refuted" gets likelier; it is no evidence that the τ is right."""
    m, ci = metrics(items, tau, population), bootstrap(items, tau, population)
    best = metrics(items, rule_tau, population)["recall"] if rule_tau is not None else None
    p, r, upper = m["precision"], m["recall"], (ci.get("precision") or [None, None])[1]
    recall_ok = best is None or (r is not None and r >= best - RECALL_TOLERANCE)
    if p is None or upper is None or max(p, upper) < target or not recall_ok:
        result = "fails"
    else:
        result = "holds" if p >= target else "not refuted"
    return {"model": model, "bank": bank, "tau": tau, "verdict": result, "precision": _round(m)["precision"],
            "precision_ci95": ci.get("precision"), "recall": _round(m)["recall"], "recall_ci95": ci.get("recall"),
            "rule_tau": rule_tau, "rule_reached": rule_reached,
            "rule_recall": round(best, 4) if best is not None else None, "recall_ok": recall_ok}


def _final_comparisons(out: Path, test_items: dict, primary: dict, taus: tuple, population: dict) -> None:
    comparisons = []
    for bank in dict.fromkeys(k[1] for k in test_items):
        for what, a, b in COMPARISONS:
            x, y = test_items.get((a[0], bank, *a[1:])), test_items.get((b[0], bank, *b[1:]))
            if x and y and x[1] is not None and y[1] is not None:
                comparisons.append({"comparison": what, "bank": bank, "a": "/".join(a), "b": "/".join(b),
                                    **paired_difference(x[0], y[0], x[1], y[1], population)})
    _write_csv(out / "comparisons.csv", comparisons,
               ["comparison", "bank", "a", "b", "precision", "precision_ci95", "recall", "recall_ci95", "f1", "f1_ci95"])
    banks, given = [], list(primary)
    for k, (model, bank) in enumerate(given):
        for other_model, earlier in given[:k]:
            if model == other_model:
                for tau in taus:
                    a, b = (with_unsure(primary[(model, x)]["all"], "left_out") for x in (bank, earlier))
                    banks.append({"model": model, "tau": tau, "bank": bank, "minus": earlier,
                                  **paired_difference(a, b, tau, tau, population)})
    _write_csv(out / "bank_comparison.csv", banks, ["model", "tau", "bank", "minus", "precision", "precision_ci95",
                                                    "recall", "recall_ci95", "f1", "f1_ci95"])
