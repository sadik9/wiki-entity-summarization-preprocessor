"""How many gold labels are enough to choose τ? Resamples a labelled gold set and applies the τ rule each time.

    relief gold label-count --gold-dir DIR --instances <run>/instances.jsonl --scores <run>/scores/roberta_full-v1/pairs.jsonl
                            [--sizes 330 600 1030] [--draws 300]

Uses all labels, the test part included: run it only after the final comparison.

Per draw: N items with replacement, stratified like the sample; copies of one item stay on one side of a 60/40 split;
τ from the 60% (highest recall at precision >= target with enough recall). The chosen τ is then judged on all labels.
Reported: the 5-95% range over the draws. It shows how much a result depends on the number of labels, not a bias.
"""
from __future__ import annotations

import random
from collections import defaultdict
from pathlib import Path

from relief.evaluate import (DEV_SHARE, MIN_RECALL, PRECISION_TARGET, check_template_set, decide, instance_scores, load_gold,
                             metrics, pick_tau, read_pairs)


def label_count(gold_dir: Path, instances: list[dict], scores: Path, sizes: list[int], draws: int = 300,
                precision_target: float = PRECISION_TARGET, min_recall: float = MIN_RECALL, templates: str = "reviewed",
                aggregation: str = "mean") -> list[dict]:
    goldset, pairs = load_gold(gold_dir, instances, final=True), read_pairs(scores)
    check_template_set(templates, pairs, scores)
    scored, population = instance_scores(pairs), goldset.population
    used = [i for i in goldset.used if goldset.labels[i]["label"] != "unsure"]
    missing = [i for i in used if not scored.get(goldset.where[i], {}).get(templates)]
    if missing:
        raise ValueError(f"{scores}: {len(missing)} gold items without {templates} scores, e.g. {missing[:5]}; is it the same run?")
    items, groups = [], defaultdict(list)
    for i in used:
        items.append({"stratum": goldset.key[i]["stratum"], "gold": goldset.labels[i]["label"] == "yes", "guarded": -1.0,
                      "score": decide(scored[goldset.where[i]][templates], aggregation, None)[0]})
        groups[goldset.key[i]["stratum"]].append(len(items) - 1)

    rng = random.Random(2026)
    span = lambda v: [round(sorted(v)[int(share * (len(v) - 1))], 4) for share in (0.05, 0.95)] if v else None
    out = []
    for size in sizes:
        taus, precision, recall, reached = [], [], [], 0
        for _ in range(draws):
            dev = []
            for members in groups.values():
                drawn = [rng.choice(members) for _ in range(max(3, round(size * len(members) / len(items))))]
                unique = sorted(set(drawn))
                rng.shuffle(unique)
                side = set(unique[:max(1, round(DEV_SHARE * len(unique)))])
                dev += [items[i] for i in drawn if i in side]
            tau, ok = pick_tau(dev, population, precision_target, min_recall)
            if tau is None:
                continue
            result = metrics(items, tau, population)
            taus.append(tau)
            precision.append(result["precision"] or 0)
            recall.append(result["recall"] or 0)
            reached += ok
        out.append({"labels": size, "tau": span(taus), "precision": span(precision), "recall": span(recall),
                    "target_reached": round(reached / draws, 3)})
    return out
