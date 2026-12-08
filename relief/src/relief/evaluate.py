"""R7 on the gold set: choose τ and the settings on a dev split, report on the test split (decision 2026-12-08).

    relief evaluate --gold-dir relief/pilot/gold-pilot-r1r4-v4 --instances <run>/instances.jsonl \
                    --scores <run>/scores/deberta/pairs.jsonl [--scores <run>/scores/roberta/pairs.jsonl] --out DIR

Settings compared (every combination):
    model        one per --scores file
    templates    reviewed | reviewed_present (past-tense templates added by the review removed) | generated | generic
    aggregation  max | mean of P(entailment) over the instance's templates
    guard        none | 0.5 (reject when the mean P(contradiction) over the templates is >= 0.5)
τ per setting: the threshold (0.01 steps) with the highest recall among those with precision >= 0.90 on the dev split.
Precision and recall are population estimates: each gold item counts for N_stratum / n_stratum instances of the run.
The split (60/40, stratified, seed 2026) is written once to <gold-dir>/split.csv and reused.
"""
from __future__ import annotations

import csv
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from relief.gold import stratum

PRECISION_TARGET = 0.90
DEV_SHARE = 0.6
SEED = 2026
TAUS = [round(t / 100, 2) for t in range(1, 100)]
TEMPLATE_SETS = ["reviewed", "reviewed_present", "generated", "generic"]
AGGREGATIONS = ["max", "mean"]
GUARDS = [None, 0.5]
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
    n = defaultdict(int)
    for it in items:
        n[it["stratum"]] += 1
    tp = fp = fn = 0.0
    for it in items:
        w = population[it["stratum"]] / n[it["stratum"]]
        predicted = it["score"] >= tau and it["guarded"] < 0
        if predicted and it["gold"]:
            tp += w
        elif predicted:
            fp += w
        elif it["gold"]:
            fn += w
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else None
    return {"precision": p, "recall": r, "f1": f}


def choose_tau(items: list[dict], population: dict) -> float | None:
    """Candidates: the 0.01 grid plus every distinct dev score (DeBERTa's scores crowd just below 1)."""
    best = None
    for tau in sorted(set(TAUS) | {round(it["score"], 6) for it in items}):
        m = metrics(items, tau, population)
        if m["precision"] is not None and m["precision"] >= PRECISION_TARGET and m["recall"] is not None:
            if best is None or m["recall"] > best[1]:
                best = (tau, m["recall"])
    return best[0] if best else None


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


def evaluate(gold_dir: Path, instances: list[dict], score_files: list[Path], out: Path) -> dict:
    with open(gold_dir / "key.csv", encoding="utf-8-sig", newline="") as f:
        key = {r["item_id"]: r for r in csv.DictReader(f)}
    with open(gold_dir / "gold_labels.csv", encoding="utf-8", newline="") as f:
        gold = {r["item_id"]: r["label"] == "yes" for r in csv.DictReader(f)}
    parts = split(gold_dir, key)
    population = defaultdict(int)
    for inst in instances:
        population["/".join(stratum(inst))] += 1
    out.mkdir(parents=True, exist_ok=True)
    rows, past_templates, test_items = [], set(), {}
    for path in score_files:
        with open(path, encoding="utf-8") as f:
            pairs = [json.loads(line) for line in f]
        past_templates |= {p["template"] for p in pairs
                           if p["sets"] == ["reviewed"] and is_past(p["template"])}           # added by the review
        model = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))["model"]
        scored = instance_scores(pairs)
        missing = [i for i, k in key.items()
                   if (k["root"], k["subject"], k["predicate"], k["object"], norm_unit(k["unit"])) not in scored]
        if missing:
            raise ValueError(f"{path}: {len(missing)} gold items without scores, e.g. {missing[:5]}")
        for template_set in TEMPLATE_SETS:
            for aggregation in AGGREGATIONS:
                for guard in GUARDS:
                    items = {"dev": [], "test": []}
                    for item, k in key.items():
                        scores = scored[(k["root"], k["subject"], k["predicate"], k["object"], norm_unit(k["unit"]))]
                        value, guarded = decide(scores[template_set], aggregation, guard)
                        items[parts[item]].append({"stratum": k["stratum"], "gold": gold[item], "score": value,
                                                   "guarded": guarded})
                    tau = choose_tau(items["dev"], population)
                    row = {"model": model, "templates": template_set, "aggregation": aggregation,
                           "guard": guard if guard is not None else "none", "tau": tau}
                    if guard is None:
                        test_items[(short(model), template_set, aggregation)] = (items["test"], tau)
                    if tau is not None:
                        dev, test = metrics(items["dev"], tau, population), metrics(items["test"], tau, population)
                        row.update({f"dev_{k}": round(v, 4) if v is not None else None for k, v in dev.items()})
                        row.update({f"test_{k}": round(v, 4) if v is not None else None for k, v in test.items()})
                        row.update({f"test_{k}_ci95": v for k, v in bootstrap(items["test"], tau, population).items()})
                    rows.append(row)
    ranked = sorted((r for r in rows if r["tau"] is not None), key=lambda r: -r["dev_recall"])
    (out / "past_tense_templates.txt").write_text("\n".join(sorted(past_templates)) + "\n", encoding="utf-8")
    columns = ["model", "templates", "aggregation", "guard", "tau", "dev_precision", "dev_recall", "dev_f1",
               "test_precision", "test_recall", "test_f1", "test_precision_ci95", "test_recall_ci95", "test_f1_ci95"]
    with open(out / "settings.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(ranked + [r for r in rows if r["tau"] is None])
    comparisons = []
    for what, a, b in COMPARISONS:
        if a in test_items and b in test_items and test_items[a][1] is not None and test_items[b][1] is not None:
            diff = paired_difference(test_items[a][0], test_items[b][0], test_items[a][1], test_items[b][1],
                                     population)
            comparisons.append({"comparison": what, "a": "/".join(a), "b": "/".join(b), **diff})
    with open(out / "comparisons.csv", "w", encoding="utf-8", newline="") as f:
        columns = ["comparison", "a", "b", "precision", "precision_ci95", "recall", "recall_ci95", "f1", "f1_ci95"]
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(comparisons)
    summary = {"gold_items": len(key), "dev": sum(v == "dev" for v in parts.values()),
               "test": sum(v == "test" for v in parts.values()), "precision_target": PRECISION_TARGET,
               "settings": len(rows), "without_tau": sum(r["tau"] is None for r in rows),
               "past_tense_templates": len(past_templates), "best_on_dev": ranked[0] if ranked else None}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
