"""R7 on the gold set: choose τ on a dev split, report on the test split (decisions 2026-12-08 and 2026-12-21).

    relief evaluate --gold-dir DIR --instances <run>/instances.jsonl --scores <run>/scores/roberta_full-v1/pairs.jsonl
                    [--scores ...] --out DIR [--tau 0.63] [--precision-target 0.90] [--min-recall 0.50] [--stability] [--final]

The τ rule (the same for every seed set): on the dev part, the τ with the highest recall at precision >= the target.
It only counts with recall >= --min-recall, because with many wrong candidates the target is easily "reached" by
keeping almost nothing. Without such a τ, the closest one is taken and marked reached = False: the highest recall among those within
one point of the best precision. With equal recall the higher precision decides. --tau tests thresholds that were fixed beforehand.
Between settings the same rule decides, applied to all of them together (joint_winner; decided 2026-12-27). The winner has this τ in
every file; each other setting has the τ the rule gives for it alone. To describe and compare the chosen settings: `relief compare`.

Without --final the test part (40%) isn't used or shown. Open it once, when everything is decided. Give every call its own --out: a folder
with the result of `relief compare` or of an earlier --final isn't overwritten.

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
    settings.csv          every setting with its τ, the best precision it can reach with enough recall, and how often a true
                          candidate scores higher than a wrong one (auc; also within one relation); test columns only with --final
    floors.csv            per setting: the best precision if a given recall must be kept
    steps.csv             per bank: each --tau and the rule's τ; precision and recall with 95% intervals, estimated
                          wrong and missed instances, and the unsure items left out / counted as no / as yes
    choices.csv           what other targets would give: τ, precision, recall per precision target and minimum recall
    curve.csv             precision and recall over τ
    groups.csv            by evidence type, link, topic, infobox yes/no, number of edges, relation, ...
    dev_errors.csv        wrong and missed dev items at the rule's τ, with evidence
    comparisons.csv       paired differences between settings, bank_comparison.csv: a bank minus the one given before it, at
                          each --tau (only with --final)
--stability adds to summary.json how often the winner wins in resamples of the dev part, and how much worse the choice looks on
items it wasn't made on (setting and τ chosen on one half of the dev part, judged on the other).
"""
from __future__ import annotations

import csv
import json
import math
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from relief.csvio import read_jsonl, read_table
from relief.gold import stratum

PRECISION_TARGET = 0.90
MIN_RECALL = 0.50                # the original WikES ground truth has recall 0.47
FLOORS = (0.0, 0.50, 0.60, 0.70, 0.75, 0.80, 0.90)
TARGETS = (0.80, 0.85, 0.90, 0.95)
WINNER_FLOORS = (0.50, 0.60, 0.70, 0.75, 0.80, 0.90)
CLOSE = 0.01                     # target not reached: τ this close to the best precision compete by recall
RECALL_TOLERANCE = 0.05          # a fixed τ may lose at most this much recall against the rule's τ
MAX_MISSING = 0.10               # more gold items without an instance than this: probably the wrong run
EPSILON = 1e-9                   # a mean of six-decimal probabilities can lie a float error below the τ it is equal to
DEV_SHARE = 0.6
SEED = 2026
TAUS = [round(t / 100, 2) for t in range(1, 100)]
TEMPLATE_SETS = ["reviewed", "reviewed_present", "generated", "generic"]
AGGREGATIONS = ["max", "mean"]
GUARDS = [None, 0.5]
PRIMARY = ("reviewed", "mean", None)
LABELS = {"yes", "no", "unsure"}
INSTANCE_FIELDS = ("root", "subject", "predicate", "object", "unit", "root_is_subject", "evidence_type", "mention_source",
                   "multi_predicate", "naming", "mention", "evidence")
PAIR_FIELDS = ("root", "subject", "predicate", "object", "unit", "template", "sets", "p_entail", "p_contra")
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
        parts = {r["item_id"]: r["split"] for r in read_table(path, ("item_id", "split"))}
        wrong = [i for i in key if parts.get(i) not in ("dev", "test")]
        if wrong:
            raise ValueError(f"{path}: {len(wrong)} items are neither dev nor test, e.g. {wrong[:5]}")
        return parts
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


@dataclass
class Gold:
    key: dict                       # item -> row of key.csv
    labels: dict                    # item -> row of gold_labels.csv
    parts: dict                     # item -> dev | test
    population: dict                # stratum -> instances of the run
    by_key: dict                    # instance key -> instance
    where: dict                     # item -> instance key
    gone: list                      # items without an instance in this run
    used: list                      # labelled items with an instance, the unsure ones included

    def counts(self, shown: tuple) -> dict:
        """What isn't used, only for the parts that may be seen."""
        seen = [i for i in self.key if self.parts[i] in shown]
        used = Counter(self.labels[i]["label"] == "unsure" for i in self.used if self.parts[i] in shown)
        return {"used": used[False], "unsure_left_out": used[True], "not_labelled_yet": sum(i not in self.labels for i in seen)}


def load_gold(gold_dir: Path, instances: list[dict], final: bool) -> Gold:
    """The labels of a gold set, checked against its key and the run. No message says what a label is: it could be a test item's."""
    key, labels = {}, {}
    for name, columns, target in (("key", ("item_id", "root", "subject", "predicate", "object", "unit", "stratum"), key),
                                  ("gold_labels", ("item_id", "label"), labels)):
        path = gold_dir / f"{name}.csv"
        rows = read_table(path, columns)
        target.update({r["item_id"]: r for r in rows})
        if len(target) != len(rows):
            raise ValueError(f"{path}: {len(rows) - len(target)} items are listed twice")
    labels = {i: r for i, r in labels.items() if r["label"]}
    for problem, found in (("aren't in key.csv", [i for i in labels if i not in key]),
                           (f"have another label than {', '.join(sorted(LABELS))}", [i for i, r in labels.items() if r["label"] not in LABELS])):
        if found:
            raise ValueError(f"{gold_dir / 'gold_labels.csv'}: {len(found)} items {problem}, e.g. {found[:5]}")
    population, by_key = defaultdict(int), {}
    for inst in instances:
        population["/".join(stratum(inst))] += 1
        by_key[key_of(inst)] = inst
    where = {i: key_of(k) for i, k in key.items()}
    gone = sorted(i for i in labels if where[i] not in by_key)
    if len(gone) > MAX_MISSING * len(labels):
        raise ValueError(f"{len(gone)} of {len(labels)} gold items have no instance in this run, e.g. {gone[:5]}; "
                         f"is it the run the sample was drawn from?")
    parts, missing = split(gold_dir, key), set(gone)
    used = [i for i in key if i in labels and i not in missing]
    for part in ("dev", "test") if final else ("dev",):
        if not any(parts[i] == part and labels[i]["label"] != "unsure" for i in used):
            raise ValueError(f"{gold_dir}: the {part} part has no labelled item")
    return Gold(key, labels, parts, population, by_key, where, gone, used)


def key_of(row: dict) -> tuple:
    return row["root"], row["subject"], row["predicate"], row["object"], norm_unit(row["unit"])


def read_pairs(path: Path) -> list[dict]:
    return read_jsonl(path, PAIR_FIELDS)


def check_template_set(templates: str, pairs: list[dict], source) -> None:
    """Refuse a template set the run wasn't scored with. Without a generated set (`score --baseline-bank`) it also isn't known which
    past-tense templates the review added, so there is no reviewed_present."""
    present = {s for p in pairs for s in p["sets"]}
    missing = {"reviewed_present": {"reviewed", "generated"}}.get(templates, {templates}) - present
    if missing:
        raise ValueError(f"{source}: the setting {templates} needs the {' and '.join(sorted(missing))} templates, which this run wasn't "
                         f"scored with" + ("; score it with --baseline-bank" if "generated" in missing else ""))


def check_out(out: Path, command: str, final: bool) -> None:
    """Refuse a folder with the result of the other command (they share file names) or of a --final run: that is made only once."""
    path = out / "summary.json"
    if path.exists():
        before = json.loads(path.read_text(encoding="utf-8"))
        other = before.get("command", "compare" if "systems" in before else "evaluate")
        if other != command:
            raise ValueError(f"{out} holds the result of `relief {other}`; give another --out")
        if before.get("final") and not final:
            raise ValueError(f"{out} holds a result with the test part (--final); give another --out")


def instance_scores(pairs: list[dict]) -> dict:
    """instance key -> template set -> list of (p_entail, p_contra); reviewed_present derived from reviewed."""
    out = defaultdict(lambda: defaultdict(list))
    for p in pairs:
        key = key_of(p)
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


def reaches(score, tau: float):
    """score >= τ, for one score or an array of them."""
    return score >= tau - EPSILON


def accepts(item: dict, tau: float) -> bool:
    return reaches(item["score"], tau) and item["guarded"] < 0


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
        predicted = accepts(it, tau)
        if predicted and it["gold"]:
            tp += w
        elif predicted:
            fp += w
        elif it["gold"]:
            fn += w
    return tp, fp, fn


def candidate(score: float) -> float:
    """The score as a τ with six decimals, cut and not rounded: rounded up, it would leave out its own item."""
    return math.floor(score * 1e6 + 1e-3) / 1e6


def curve(items: list[dict], population: dict) -> list[tuple]:
    """(τ, precision, recall) for the 0.01 grid and every distinct score, ascending τ; the same numbers as metrics()."""
    n = defaultdict(int)
    for it in items:
        n[it["stratum"]] += 1
    weight = lambda it: population[it["stratum"]] / n[it["stratum"]]
    positives = sum(weight(it) for it in items if it["gold"])
    ordered = sorted((it for it in items if it["guarded"] < 0), key=lambda it: -it["score"])
    points, tp, accepted, k = [], 0.0, 0.0, 0
    for tau in sorted(set(TAUS) | {candidate(it["score"]) for it in items}, reverse=True):
        while k < len(ordered) and reaches(ordered[k]["score"], tau):
            w = weight(ordered[k])
            accepted += w
            tp += w if ordered[k]["gold"] else 0
            k += 1
        if accepted and positives:
            points.append((tau, tp / accepted, tp / positives))
    return points[::-1]


def joint_winner(settings: dict, target: float = PRECISION_TARGET, min_recall: float = MIN_RECALL) -> tuple | None:
    """The τ rule over all settings together (user, 2026-12-27): name -> [(τ, precision, recall)] in, (name, τ, precision, recall,
    reached) out. Only τ with recall >= min_recall count. Target reached by any setting: the highest recall at the target. Else: among
    everything within one point of the best precision, the highest recall (user, 2026-12-21: the very highest precision can cost a
    lot of recall for a difference that is only noise). With equal recall the higher precision, then the setting and τ listed first."""
    points = [(name, tau, round(p, 9), round(r, 9)) for name, rows in settings.items() for tau, p, r in rows]
    points = [x for x in points if x[3] >= min_recall]
    if not points:
        return None
    reached = [x for x in points if x[2] >= target]
    best = max(x[2] for x in points)
    name, tau, p, r = max(reached or [x for x in points if x[2] >= best - CLOSE], key=lambda x: (x[3], x[2]))
    return name, tau, p, r, bool(reached)


def pick_tau(items: list[dict], population: dict, target: float = PRECISION_TARGET,
             min_recall: float = MIN_RECALL) -> tuple[float | None, bool]:
    """The τ rule for one setting alone: (τ, target reached)."""
    found = joint_winner({"": curve(items, population)}, target, min_recall)
    return (found[1], found[4]) if found else (None, False)


def best_precision(points: list[tuple], floor: float) -> float | None:
    """The highest precision of a setting if at least this recall must be kept."""
    return max((p for _, p, r in points if r >= floor), default=None)


def auc(score, weight, gold) -> float | None:
    """How often a true candidate scores higher than a wrong one, weighted; a tie counts half. 0.5 is chance."""
    score, weight, gold = np.round(score, 9), np.asarray(weight), np.asarray(gold, dtype=bool)       # equal means can differ by a float error
    a, b = score[gold], score[~gold]
    if not len(a) or not len(b):
        return None
    wins = (a[:, None] > b[None]) + 0.5 * (a[:, None] == b[None])
    return float(weight[gold] @ wins @ weight[~gold] / (weight[gold].sum() * weight[~gold].sum()))


def auc_same_relation(score, weight, gold, relations: list) -> float | None:
    """auc over the pairs of the same relation and direction only."""
    members = defaultdict(list)
    for k, r in enumerate(relations):
        members[r].append(k)
    score, weight, gold, total, pairs = np.asarray(score), np.asarray(weight), np.asarray(gold, dtype=bool), 0.0, 0.0
    for ix in members.values():
        value = auc(score[ix], weight[ix], gold[ix])
        if value is not None:
            w = weight[ix][gold[ix]].sum() * weight[ix][~gold[ix]].sum()
            total, pairs = total + w * value, pairs + w
    return total / pairs if pairs else None


def _points(score, weight, gold) -> list[tuple]:
    """(τ, precision, recall) at every distinct score, fast; rejected by the guard = a negative score."""
    score = np.round(score, 9)
    order = np.argsort(-score, kind="stable")
    s, w, g = score[order], weight[order], gold[order]
    tp, accepted, true = np.cumsum(w * g), np.cumsum(w), (w * g).sum()
    last = np.append(s[1:] != s[:-1], True) & (s >= 0)
    return list(zip(s[last].tolist(), (tp / accepted)[last].tolist(), (tp / true)[last].tolist())) if true else []


def stability(settings: dict, strata: list[str], weight, gold, target: float, min_recall: float, resamples: int = 300,
              halves: int = 200) -> dict:
    """How much the choice of the setting and its τ depends on the dev items (name -> scores in)."""
    weight, gold, strata = np.asarray(weight), np.asarray(gold, dtype=bool), np.asarray(strata)
    groups = [np.flatnonzero(strata == s) for s in sorted(set(strata))]
    pick = lambda ix: joint_winner({n: _points(s[ix], weight[ix], gold[ix]) for n, s in settings.items()}, target, min_recall)
    rng, wins = np.random.default_rng(SEED), Counter()
    for _ in range(resamples):
        winner = pick(np.concatenate([rng.choice(g, len(g)) for g in groups]))
        if winner:
            wins[winner[0]] += 1
    rng, results = np.random.default_rng(SEED), []
    for _ in range(halves):
        chosen, judged = [], []
        for g in groups:
            shuffled = rng.permutation(g)
            half = len(shuffled) // 2 + (rng.random() < 0.5) * (len(shuffled) % 2)
            chosen += list(shuffled[:half])
            judged += list(shuffled[half:])
        winner = pick(np.array(chosen))
        if winner and gold[judged].any():
            accepted, w, g = reaches(settings[winner[0]][judged], winner[1]), weight[judged], gold[judged]
            tp = w[accepted & g].sum()
            results.append((winner[2], winner[3], tp / w[accepted].sum() if accepted.any() else 0.0, tp / w[g].sum()))
    mean = [round(float(v), 4) for v in np.mean(results, axis=0)] if results else [None] * 4
    return {"resamples": resamples, "wins": dict(wins.most_common()), "halves": halves,
            "on_the_half_it_was_chosen_on": {"precision": mean[0], "recall": mean[1]},
            "on_the_other_half": {"precision": mean[2], "recall": mean[3]}}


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
        out[f"{k}_ci95"] = [round(d[int(0.025 * len(d))], 4), round(d[int(0.975 * len(d)) - 1], 4)] if d else None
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
             setting: tuple = PRIMARY, check_stability: bool = False) -> dict:
    check_out(out, "evaluate", final)
    goldset = load_gold(gold_dir, instances, final)
    key, parts, population, by_key, where, used = (goldset.key, goldset.parts, goldset.population, goldset.by_key, goldset.where,
                                                   goldset.used)
    labels = {i: r["label"] for i, r in goldset.labels.items()}
    roots, topics = roots or {}, topics or {}
    shown = ("dev", "test", "all") if final else ("dev",)

    # every setting with its scores on the gold items
    past_templates, scores_of_run, wording, candidates, curve_of, scores_of, dev_items = set(), {}, {}, {}, {}, {}, None
    for path in score_files:
        pairs = read_pairs(path)
        past_templates |= {p["template"] for p in pairs
                           if p["sets"] == ["reviewed"] and is_past(p["template"])}           # added by the review
        manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
        model, bank = manifest["model"], Path(manifest.get("bank") or "unknown").name
        run = short(model), bank
        if run in scores_of_run:
            raise ValueError(f"{path}: a second --scores file for {'/'.join(run)}; evaluate them in separate calls")
        scored = instance_scores(pairs)
        missing = [i for i in used if where[i] not in scored]
        if missing:
            raise ValueError(f"{path}: {len(missing)} gold items without scores, e.g. {missing[:5]}")
        scores_of_run[run] = {where[i]: scored[where[i]] for i in used}
        # a run scored without --baseline-bank has no generated set, and then no meaningful reviewed_present either
        present = {name for i in used for name, values in scored[where[i]].items() if values}
        available = [t for t in TEMPLATE_SETS if t in present and (t != "reviewed_present" or "generated" in present)]
        if setting[0] not in available:
            raise ValueError(f"{path}: no scores for the setting {'/'.join(str(x or 'none') for x in setting)}")
        for template_set in available:
            missing = [i for i in used if not scored[where[i]].get(template_set)]
            if missing:
                raise ValueError(f"{path}: {len(missing)} gold items without {template_set} scores, e.g. {missing[:5]}")
            for aggregation in AGGREGATIONS:
                for guard in GUARDS:
                    items = {"dev": [], "test": []}
                    for item in used:
                        value, guarded = decide(scored[where[item]][template_set], aggregation, guard)
                        items[parts[item]].append({"item": item, "stratum": key[item]["stratum"], "score": value,
                                                   "gold": labels[item] == "yes", "unsure": labels[item] == "unsure",
                                                   "guarded": guarded})
                    settled = {part: with_unsure(x, "left_out") for part, x in items.items()}
                    name = "/".join((*run, template_set, aggregation, str(guard or "none")))
                    candidates[name] = {"run": run, "model": model, "setting": (template_set, aggregation, guard), "items": items,
                                        "settled": settled}
                    curve_of[name], dev_items = curve(settled["dev"], population), weigh(settled["dev"], population)
                    scores_of[name] = np.array([-1.0 if i["guarded"] >= 0 else i["score"] for i in dev_items])
        for i in used:
            for _, _, template in scored[where[i]].get("generic", []):
                wording[where[i][2]] = template

    # one τ per setting: the winner's comes from the rule over all settings, every other one from the rule for this setting alone
    winner = joint_winner(curve_of, precision_target, min_recall)
    rows, test_items, steps, choices, curves, groups, errors = [], {}, [], [], [], [], []
    primary, chosen, fixed, fixed_rule = {}, {}, {}, {}                 # the last two for PRIMARY
    for name, c in candidates.items():
        run, (template_set, aggregation, guard), items, settled = c["run"], c["setting"], c["items"], c["settled"]
        if winner and name == winner[0]:
            tau, reached = winner[1], winner[4]
        else:
            tau, reached = pick_tau(settled["dev"], population, precision_target, min_recall)
        w, g = [i["weight"] for i in dev_items], [i["gold"] for i in dev_items]
        row = {"model": c["model"], "bank": run[1], "templates": template_set, "aggregation": aggregation,
               "guard": guard if guard is not None else "none", "tau": tau, "reached": reached, "name": name,
               "best_precision": best_precision(curve_of[name], min_recall), "auc": auc(scores_of[name], w, g),
               "auc_same_relation": auc_same_relation(scores_of[name], w, g, [
                   (key[i["item"]]["predicate"], by_key[where[i["item"]]]["root_is_subject"]) for i in dev_items])}
        row |= {k: round(row[k], 4) for k in ("best_precision", "auc", "auc_same_relation") if row[k] is not None}
        if guard is None:
            test_items[(*run, template_set, aggregation)] = (settled["test"], tau)
        if tau is not None:
            row |= _round(metrics(settled["dev"], tau, population), "dev_")
            if final:
                row |= _round(metrics(settled["test"], tau, population), "test_")
                row |= {f"test_{k}_ci95": v for k, v in bootstrap(settled["test"], tau, population).items()}
        rows.append(row)
        for wanted, of_run, tau_of_run in ((PRIMARY, fixed, fixed_rule), (setting, primary, chosen)):
            if c["setting"] == wanted:
                of_run[run], tau_of_run[run] = {**items, "all": items["dev"] + items["test"]}, (tau, reached)
    for run in primary:
        _errors(errors, primary[run]["dev"], chosen[run][0], *run, where, by_key, scores_of_run[run], setting[0])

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
                                  "items": len(counted), "accepted": sum(accepts(i, tau) for i in counted),
                                  "precision": _round(m)["precision"], "precision_ci95": ci.get("precision"),
                                  "recall": _round(m)["recall"], "recall_ci95": ci.get("recall"),
                                  "wrong_instances": round(wrong), "missed_instances": round(missed)})
        dev, test = (with_unsure(items[p], "left_out") for p in ("dev", "test"))
        options = [(target, floor, *(chosen[(name, bank)] if (target, floor) == (precision_target, min_recall)
                                     else pick_tau(dev, population, target, floor)))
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
                                       "accepted": sum(accepts(i, tau) for i in some),
                                       **_round(metrics(some, tau, population))})

    ranked = sorted((r for r in rows if r["tau"] is not None), key=lambda r: (
        r["name"] != (winner and winner[0]), not r["reached"], -r["dev_recall"] if r["reached"] else -r["best_precision"]))
    out.mkdir(parents=True, exist_ok=True)
    (out / "past_tense_templates.txt").write_text("\n".join(sorted(past_templates)) + "\n", encoding="utf-8")
    columns = ["model", "bank", "templates", "aggregation", "guard", "tau", "reached", "dev_precision", "dev_recall",
               "dev_f1", "best_precision", "auc", "auc_same_relation"] + (["test_precision", "test_recall", "test_f1", "test_precision_ci95", "test_recall_ci95",
                             "test_f1_ci95"] if final else [])
    _write_csv(out / "settings.csv", ranked + [r for r in rows if r["tau"] is None], columns)
    floors = [{"setting": n, **{f"recall>={f}": None if best_precision(c, f) is None else round(best_precision(c, f), 4)
                                for f in WINNER_FLOORS}} for n, c in curve_of.items()]
    for name, table in (("steps", steps), ("choices", choices), ("curve", curves), ("groups", groups),
                        ("floors", floors)):
        _write_csv(out / f"{name}.csv", table)
    _write_csv(out / "dev_errors.csv", errors, ERROR_COLUMNS)
    summary = {"command": "evaluate", "gold_items": len(key), **goldset.counts(shown), "without_instance": goldset.gone,
               "dev": goldset.counts(("dev",))["used"], "test": goldset.counts(("test",))["used"] if final else None, "final": final,
               "precision_target": precision_target, "min_recall": min_recall,
               "setting": "/".join(str(x or "none") for x in setting), "settings": len(rows),
               "not_reached": sum(not r["reached"] for r in rows), "past_tense_templates": len(past_templates),
               "best_on_dev": ranked[0] if ranked else None,
               "winner": dict(zip(("setting", "tau", "dev_precision", "dev_recall", "reached"),
                                  (winner[0], winner[1], round(winner[2], 4), round(winner[3], 4), winner[4]))) if winner else None,
               "primary": [{"model": m, "bank": b, "tau": t, "reached": ok} for (m, b), (t, ok) in chosen.items()]}
    if check_stability and dev_items:
        different = {}                 # without the guard variants (they hardly differ) unless one won, and equal settings once
        for name, s in scores_of.items():
            if (name.endswith("/none") or winner and name == winner[0]) and not any(np.array_equal(s, other) for other in different.values()):
                different[name] = s
        summary["stability"] = stability(different, [i["stratum"] for i in dev_items], [i["weight"] for i in dev_items],
                                         [i["gold"] for i in dev_items], precision_target, min_recall)
    if final:
        _final_comparisons(out, test_items, fixed, taus, population)
        summary["fixed_tau"] = [
            verdict(name, bank, tau, *fixed_rule[(name, bank)], with_unsure(items["all"], "left_out"), population,
                    precision_target) for (name, bank), items in fixed.items() for tau in taus]
    (out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return summary


ERROR_COLUMNS = ["model", "bank", "item_id", "error", "score", "tau", "root", "subject", "predicate", "object", "direction", "mention",
                 "found_by", "evidence", "context", "templates"]


def _errors(errors, dev, tau, model, bank, where, by_key, scored, template_set) -> None:
    for it in dev:
        accepted = tau is not None and accepts(it, tau)
        if it["unsure"] or accepted == it["gold"]:
            continue
        inst = by_key[where[it["item"]]]
        errors.append({"model": model, "bank": bank, "item_id": it["item"], "error": "wrong" if accepted else "missed",
                       "score": round(it["score"], 4), "tau": tau, "root": inst["root"], "subject": inst["subject"],
                       "predicate": inst["predicate"], "object": inst["object"],
                       "direction": "forward" if inst["root_is_subject"] else "inverse", "mention": inst["mention"],
                       "found_by": inst["mention_source"], "evidence": inst["evidence"], "context": inst.get("context", ""),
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
