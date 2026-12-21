"""How many gold labels are enough to choose τ? Resamples a labelled gold set and applies the τ rule each time.

    PYTHONPATH=src python scripts/label_count.py --gold-dir DIR --instances <run>/instances.jsonl \
        --scores <run>/scores/roberta_full-v1/pairs.jsonl [--sizes 330 600 1030] [--draws 300]

Per draw: N items with replacement, stratified like the sample; copies of one item stay on one side of a 60/40 split;
τ from the 60% (highest recall at precision >= target with enough recall). The chosen τ is then judged on all labels.
Reported: the 5-95% range over the draws. It shows how much a result depends on the number of labels, not a bias.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from relief.csvio import read_csv
from relief.evaluate import DEV_SHARE, MIN_RECALL, PRECISION_TARGET, decide, instance_scores, metrics, norm_unit, pick_tau
from relief.gold import stratum


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--gold-dir", "--instances", "--scores"):
        parser.add_argument(name, required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=[330, 600, 1030])
    parser.add_argument("--draws", type=int, default=300)
    parser.add_argument("--precision-target", type=float, default=PRECISION_TARGET)
    parser.add_argument("--min-recall", type=float, default=MIN_RECALL)
    args = parser.parse_args()

    population = defaultdict(int)
    with open(args.instances, encoding="utf-8") as f:
        for line in f:
            population["/".join(stratum(json.loads(line)))] += 1
    with open(args.scores, encoding="utf-8") as f:
        scored = instance_scores([json.loads(line) for line in f])
    labels = {r["item_id"]: r["label"] for r in read_csv(Path(args.gold_dir) / "gold_labels.csv")}
    items, groups = [], defaultdict(list)
    for k in read_csv(Path(args.gold_dir) / "key.csv"):
        values = scored.get((k["root"], k["subject"], k["predicate"], k["object"], norm_unit(k["unit"])))
        if values and labels.get(k["item_id"]) in ("yes", "no"):
            items.append({"stratum": k["stratum"], "gold": labels[k["item_id"]] == "yes", "guarded": -1.0,
                          "score": decide(values["reviewed"], "mean", None)[0]})
            groups[k["stratum"]].append(len(items) - 1)

    rng = random.Random(2026)
    span = lambda v: f"{sorted(v)[int(.05 * (len(v) - 1))]:.2f}-{sorted(v)[int(.95 * (len(v) - 1))]:.2f}"
    print("labels | chosen τ | precision | recall | target reached")
    for size in args.sizes:
        taus, precision, recall, reached = [], [], [], 0
        for _ in range(args.draws):
            dev = []
            for members in groups.values():
                drawn = [rng.choice(members) for _ in range(max(3, round(size * len(members) / len(items))))]
                unique = sorted(set(drawn))
                rng.shuffle(unique)
                side = set(unique[:max(1, round(DEV_SHARE * len(unique)))])
                dev += [items[i] for i in drawn if i in side]
            tau, ok = pick_tau(dev, population, args.precision_target, args.min_recall)
            if tau is None:
                continue
            result = metrics(items, tau, population)
            taus.append(tau)
            precision.append(result["precision"] or 0)
            recall.append(result["recall"] or 0)
            reached += ok
        print(f"{size:6d} | {span(taus)} | {span(precision)} | {span(recall)} | {reached / args.draws:.0%}")


if __name__ == "__main__":
    main()
