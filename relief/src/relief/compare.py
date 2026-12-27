"""Compare finished settings on the same gold labels: everything a report about them needs (Phase 7, steps A, B, C).

    relief compare --gold-dir DIR --instances <run>/instances.jsonl --out DIR [--seeds seeds.csv]
                   --system A=<run>/scores/roberta_full-v1/pairs.jsonl@0.63
                   --system C=<run>/scores/deberta_full-v2/pairs.jsonl@0.99215@reviewed_present/mean/none
                   [--bank bank/full-v1/bank.tsv [--bank bank/full-v2/bank.tsv]] [--reference <other run>/instances.jsonl]
                   [--final]

A system is a scored run with a fixed τ and a setting (default reviewed/mean/none). `relief evaluate` finds the τ, this
command describes and compares what the chosen settings do. Precision and recall are weighted estimates for the run, as
in `evaluate`; intervals come from 1,000 stratified resamples, differences are paired (the same resamples for both).
"original" is the original WikES ground truth on the same items. Without --final only the dev part is used. Give it an --out of its
own: a folder with the result of `relief evaluate` or of an earlier --final isn't overwritten.

Written to --out:
    systems.csv       per system: precision, recall, F1 with intervals, estimated wrong and missed instances, share of true
                      and wrong candidates accepted, accepted instances of the whole run, how many lie close to τ, and how
                      often a true candidate scores higher than a wrong one (auc; also within one relation)
    differences.csv   every system minus each earlier one and minus "original"; items that change sides
    flips.csv         the items that change sides, from each system to the next
    groups.csv        by evidence, mention, topic, infobox, edges, who labelled the item, one or several passages of the fact, ...;
                      with --bank by the state of the templates, with --reference by whether the relation occurs in that run
    relations.csv     per relation and direction: accepted instances of the run, true and wrong items accepted
    templates.csv     per single template: the true and wrong items it would accept alone
    errors.csv        every wrong and missed item with its evidence and the score of each template
    borderline.csv    items whose note calls them borderline: as labelled, left out, as no, as yes
    summary.json      the main figures and the reasons of the wrong items
"""
from __future__ import annotations

import csv
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from relief.csvio import read_csv
from relief.evaluate import (EPSILON, PRIMARY, SEED, _write_csv, auc, auc_same_relation, bootstrap, check_out, check_template_set,
                             decide, instance_scores, item_groups, key_of, load_gold, metrics, reaches, read_pairs, weigh,
                             weighted_counts)

GROUPS = ("evidence", "mention", "predicates", "naming", "topic", "infobox", "edges", "labelled_by", "passages_of_the_fact")
ORIGINAL = "original"
SYSTEM = re.compile(r"(?P<name>[^=]+)=(?P<scores>.+?)@(?P<tau>[^@/\\]+)(?:@(?P<setting>[^@/\\]+/[^@/\\]+/[^@/\\]+))?")
FLIP_COLUMNS = ["part", "from", "to", "effect", "item_id", "score_from", "score_to", "relation", "mention", "evidence"]
ERROR_COLUMNS = ["part", "system", "item_id", "error", "score", "tau", "weight", "reason", "borderline", "root", "subject", "predicate",
                 "object", "direction", "topic", "evidence_type", "mention", "evidence", "context", "templates"]
RESAMPLES = 1000
ARTICLE_RESAMPLES = 2000


def parse_system(text: str) -> dict:
    """NAME=PAIRS.jsonl@TAU[@TEMPLATES/AGGREGATION/GUARD]"""
    found = SYSTEM.fullmatch(text)
    name = found["name"].strip() if found else ""
    if not name or name.lower() == ORIGINAL:
        raise ValueError(f"--system {text!r}: expected NAME=PAIRS.jsonl@TAU or NAME=PAIRS.jsonl@TAU@TEMPLATES/AGGREGATION/GUARD, "
                         f"with another name than {ORIGINAL}")
    templates, aggregation, guard = found["setting"].split("/") if found["setting"] else PRIMARY
    try:
        tau, guard = float(found["tau"]), None if guard in (None, "none") else float(guard)
    except ValueError as error:
        raise ValueError(f"--system {text!r}: {error}") from None
    if templates not in ("reviewed", "reviewed_present", "generated", "generic") or aggregation not in ("mean", "max"):
        raise ValueError(f"--system {text!r}: unknown setting {found['setting']!r}")
    if not 0 <= tau <= 1 or guard is not None and not 0 <= guard <= 1:                      # also refuses nan
        raise ValueError(f"--system {text!r}: τ and guard must lie between 0 and 1")
    return {"name": name, "scores": Path(found["scores"]), "tau": tau, "setting": (templates, aggregation, guard)}


def relation_of(instance: dict) -> tuple:
    return instance["predicate"], "forward" if instance["root_is_subject"] else "inverse"


def active_templates(bank: Path) -> tuple[dict, set]:
    """(property, direction) -> usable templates; and the reviewed rows."""
    usable, reviewed = defaultdict(set), set()
    bank = bank / "bank.tsv" if bank.is_dir() else bank
    with open(bank, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        missing = {"property_id", "direction", "template", "source", "usable"} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{bank} is no template bank: no column {', '.join(sorted(missing))}")
        for r in reader:
            row = (r["property_id"], r["direction"])
            if r.get("reviewed") == "True":
                reviewed.add(row)
            if r.get("usable") == "True" and r["source"] != "generic":
                usable[row].add(r["template"])
    return usable, reviewed


def template_state(banks: list[Path]):
    """relation -> what the review did with its templates; with two banks the second one is the later version."""
    if not banks:
        return None
    first, reviewed = active_templates(banks[0])
    if len(banks) == 1:
        return lambda r: "reviewed" if r in reviewed else "not reviewed"
    second, reviewed_later = active_templates(banks[1])

    def state(r):
        if first.get(r, set()) != second.get(r, set()):
            return "changed in the review"
        return "reviewed before" if r in reviewed else "reviewed now, kept" if r in reviewed_later else "not reviewed"
    return state


def borderline_items(gold_dir: Path, word: str) -> set:
    found = set()
    for name in ("annotator_A.csv", "annotator_B.csv", "calibration.csv"):
        if (gold_dir / name).exists():
            found |= {r.get("item_id") for r in read_csv(gold_dir / name) if word in (r.get("note") or "").lower()}
    return found


class Resamples:
    """The same 1,000 stratified resamples of a part for every system, so that differences are paired."""

    def __init__(self, items: list[dict], iterations: int = RESAMPLES):
        groups = defaultdict(list)
        for k, it in enumerate(items):
            groups[it["stratum"]].append(k)
        rng = random.Random(SEED)
        self.draws = [np.array([rng.choice(g) for g in groups.values() for _ in g]) for _ in range(iterations)]
        self.weight = np.array([it["weight"] for it in items])
        self.gold = np.array([it["gold"] for it in items])

    def precision_recall(self, accepted: np.ndarray, index) -> tuple:
        w, gold, a = self.weight[index], self.gold[index], accepted[index]
        tp, chosen, true = w[a & gold].sum(), w[a].sum(), w[gold].sum()
        return (tp / chosen if chosen else None), (tp / true if true else None)

    def difference(self, a: np.ndarray, b: np.ndarray, keep: np.ndarray | None = None) -> dict:
        """b - a, with 95% intervals; keep: only these items (the weights stay those of the whole part)."""
        everything = np.arange(len(self.gold)) if keep is None else np.flatnonzero(keep)
        point = [self.precision_recall(x, everything) for x in (a, b)]
        drawn = [[], []]
        for ix in self.draws:
            ix = ix if keep is None else ix[keep[ix]]
            pa, pb = self.precision_recall(a, ix), self.precision_recall(b, ix)
            for j in (0, 1):
                if pa[j] is not None and pb[j] is not None:
                    drawn[j].append(pb[j] - pa[j])
        out = {}
        for j, name in enumerate(("precision", "recall")):
            known = point[0][j] is not None and point[1][j] is not None
            out[name] = round(float(point[1][j] - point[0][j]), 4) if known else None
            out[f"{name}_ci95"] = interval(drawn[j])
        return out


def rounded(value: float | None) -> float | None:
    return None if value is None else round(float(value), 4)


def interval(values: list) -> list | None:
    v = sorted(values)
    return [round(float(v[int(0.025 * len(v))]), 4), round(float(v[int(0.975 * len(v)) - 1]), 4)] if v else None


def article_intervals(weight, gold, accepted, articles: list) -> dict:
    """Intervals with whole articles resampled instead of single items: items of one article aren't independent."""
    members = defaultdict(list)
    for k, a in enumerate(articles):
        members[a].append(k)
    rng, names, drawn = random.Random(SEED), list(members), ([], [])
    for _ in range(ARTICLE_RESAMPLES):
        ix = np.array([k for a in rng.choices(names, k=len(names)) for k in members[a]])
        w, g, a = weight[ix], gold[ix], accepted[ix]
        tp = w[a & g].sum()
        if a.any() and g.any():
            drawn[0].append(tp / w[a].sum())
            drawn[1].append(tp / w[g].sum())
    return {"precision_ci95_articles": interval(drawn[0]), "recall_ci95_articles": interval(drawn[1])}


def line(items: list[dict], population: dict) -> dict:
    """Precision, recall, F1 with intervals and the estimated instances; items carry score 1 (accepted) or 0 and a weight."""
    m, ci = metrics(items, 0.5, population), bootstrap(items, 0.5, population)
    _, wrong, missed = weighted_counts(items, 0.5, population)
    r = lambda v: None if v is None else round(v, 6)                    # six decimals: rounding twice can change the third
    return {"items": len(items), "yes": sum(i["gold"] for i in items), "accepted": sum(i["score"] > 0.5 for i in items),
            "precision": r(m["precision"]), "precision_ci95": ci.get("precision"), "recall": r(m["recall"]),
            "recall_ci95": ci.get("recall"), "f1": r(m["f1"]), "wrong_instances": round(wrong), "missed_instances": round(missed)}


def compare(gold_dir: Path, instances: list[dict], systems: list[dict], out: Path, final: bool = False,
            roots: dict | None = None, topics: dict | None = None, banks: list[Path] = (), reference: list[dict] | None = None,
            borderline_word: str = "borderline") -> dict:
    if len({s["name"] for s in systems}) != len(systems):
        raise ValueError("two systems have the same name")
    check_out(out, "compare", final)
    if not all("in_original_gt" in i for i in instances):
        raise ValueError("the instances don't say which facts are in the original ground truth (in_original_gt)")
    goldset = load_gold(gold_dir, instances, final)
    key, labels, parts, population, by_key, where = (goldset.key, goldset.labels, goldset.parts, goldset.population, goldset.by_key,
                                                     goldset.where)
    used, roots, topics = [i for i in goldset.used if labels[i]["label"] != "unsure"], roots or {}, topics or {}
    state, known = template_state(list(banks)), {relation_of(i) for i in reference} if reference is not None else None
    borderline = borderline_items(gold_dir, borderline_word)
    size = Counter(relation_of(i) for i in instances)
    passages = Counter(k[:4] for k in by_key)                           # by_key: a run can list a passage twice

    # decisions of every system, for all instances of the run and for the gold items
    cache, decided, wording = {}, {}, {}
    for s in systems:
        if s["scores"] not in cache:
            pairs = read_pairs(s["scores"])
            wording.update({p["predicate"]: p["template"] for p in pairs if "generic" in p["sets"]})
            cache[s["scores"]] = pairs, instance_scores(pairs)
        (pairs, scored), (templates, aggregation, guard) = cache[s["scores"]], s["setting"]
        check_template_set(templates, pairs, f"system {s['name']}")
        value = {}
        for k in by_key:
            rows = scored.get(k, {}).get(templates)
            if not rows:
                raise ValueError(f"system {s['name']}: no {templates} scores for {k}; is it the same run?")
            score, guarded = decide(rows, aggregation, guard)
            value[k] = (score, reaches(score, s["tau"]) and guarded < 0, rows, score if guarded < 0 else -1.0)
        decided[s["name"]] = value
    decided[ORIGINAL] = {k: (float(bool(i["in_original_gt"])), bool(i["in_original_gt"]), [], 0.0) for k, i in by_key.items()}
    names = [s["name"] for s in systems]
    tau = {s["name"]: s["tau"] for s in systems}

    shown = ("dev", "test", "all") if final else ("dev",)
    main, differences, flips, groups, relations, single, errors, border, reasons = [], [], [], [], [], [], [], [], {}
    for part in shown:
        chosen = [i for i in used if part in (parts[i], "all")]
        base = weigh([{"item": i, "stratum": key[i]["stratum"], "gold": labels[i]["label"] == "yes", "guarded": -1.0} for i in chosen],
                     population)
        rel = [relation_of(by_key[where[i]]) for i in chosen]
        of = [item_groups(key[i], roots.get(key[i]["root"], {}), topics.get(key[i]["root"], ""), by_key[where[i]], wording) for i in chosen]
        of = [{**g, "labelled_by": labels[i].get("source") or "unknown", "passages_of_the_fact": "one" if passages[where[i][:4]] == 1 else "several"}
              for g, i in zip(of, chosen)]
        if state:
            of = [{**g, "templates": state(r)} for g, r in zip(of, rel)]
        if known is not None:
            of = [{**g, "relation_in_reference": "yes" if r in known else "no"} for g, r in zip(of, rel)]
        columns = [g for g in (*GROUPS, "templates", "relation_in_reference") if g in of[0]]
        gold, weight = np.array([b["gold"] for b in base]), np.array([b["weight"] for b in base])
        samples = Resamples(base)
        raw = {n: np.array([decided[n][where[i]][0] for i in chosen]) for n in (*names, ORIGINAL)}
        accepted = {n: np.array([decided[n][where[i]][1] for i in chosen]) for n in (*names, ORIGINAL)}
        rank = {n: np.array([decided[n][where[i]][3] for i in chosen]) for n in names}                  # rejected by the guard: last
        ranked = {n: (auc(rank[n], weight, gold), auc_same_relation(rank[n], weight, gold, rel)) for n in names}
        as_items = lambda n, keep=None: [{**b, "score": float(a)} for k, (b, a) in enumerate(zip(base, accepted[n])) if keep is None or keep[k]]

        for n in (*names, ORIGINAL):
            row = {"part": part, "system": n, "tau": tau.get(n), **line(as_items(n), population)}
            row["true_accepted"] = row["recall"]
            row["wrong_accepted"] = round(float(weight[accepted[n] & ~gold].sum() / weight[~gold].sum()), 4) if (~gold).any() else None
            row["run_accepted"], row["run_instances"] = sum(decided[n][key_of(i)][1] for i in instances), len(instances)
            if n in tau:
                close = [abs(decided[n][key_of(i)][0] - tau[n]) for i in instances]
                row |= {"run_within_0.01": sum(d <= 0.01 + EPSILON for d in close), "run_within_0.001": sum(d <= 0.001 + EPSILON for d in close),
                        "auc": rounded(ranked[n][0]), "auc_same_relation": rounded(ranked[n][1])}
                missed = [k for k in np.flatnonzero(gold & ~accepted[n])]
                row["missed_though_one_template_reaches_tau"] = sum(
                    reaches(max(x[0] for x in decided[n][where[chosen[k]]][2]), tau[n]) for k in missed)
            row |= article_intervals(weight, gold, accepted[n], [key[i]["root"] for i in chosen])
            main.append(row)
            reasons[f"{part}/{n}"] = dict(Counter(labels[i]["reason"] or "" for k, i in enumerate(chosen) if accepted[n][k] and not gold[k]).most_common())

        for k, b in enumerate(names):
            for a in names[:k] + [ORIGINAL]:
                row = {"part": part, "system": b, "minus": a, **samples.difference(accepted[a], accepted[b])}
                if a != ORIGINAL:
                    drawn = ([], [])
                    for ix in samples.draws:
                        same = [rel[j] for j in ix]
                        for j, measure in enumerate((auc, lambda *x: auc_same_relation(*x, same))):
                            values = [measure(rank[n][ix], weight[ix], gold[ix]) for n in (a, b)]
                            if None not in values:                      # a tiny sample can hold only true or only wrong items
                                drawn[j].append(values[1] - values[0])
                    for j, name in enumerate(("auc", "auc_same_relation")):
                        if None not in (ranked[a][j], ranked[b][j]):
                            row[name], row[f"{name}_ci95"] = round(ranked[b][j] - ranked[a][j], 4), interval(drawn[j])
                for name, changed in (("true_found", gold & ~accepted[a] & accepted[b]), ("true_lost", gold & accepted[a] & ~accepted[b]),
                                      ("wrong_let_in", ~gold & ~accepted[a] & accepted[b]), ("wrong_removed", ~gold & accepted[a] & ~accepted[b])):
                    row[name], row[f"{name}_instances"] = int(changed.sum()), round(float(weight[changed].sum()))
                differences.append(row)
        for a, b in zip(names, names[1:]):
            for k in np.flatnonzero(accepted[a] != accepted[b]):
                flips.append({"part": part, "from": a, "to": b, "effect": ("true " if gold[k] else "wrong ") + ("accepted" if accepted[b][k] else "rejected"),
                              "item_id": chosen[k], "score_from": round(float(raw[a][k]), 6), "score_to": round(float(raw[b][k]), 6),
                              "relation": of[k]["relation"], "mention": by_key[where[chosen[k]]]["mention"], "evidence": by_key[where[chosen[k]]]["evidence"]})

        for g in columns:
            for value in sorted({x[g] for x in of}):
                keep = np.array([x[g] == value for x in of])
                for k, n in enumerate((*names, ORIGINAL)):
                    row = {"part": part, "group": g, "value": value, "system": n, **line(as_items(n, keep), population)}
                    if 0 < k < len(names):
                        d = samples.difference(accepted[names[k - 1]], accepted[n], keep)
                        row |= {"minus": names[k - 1], **{f"difference_{x}": y for x, y in d.items()}}
                    groups.append(row)

        for n in names:
            run = Counter(relation_of(i) for i in instances if decided[n][key_of(i)][1])
            for r in sorted(size, key=lambda r: -size[r]):
                at = [k for k, x in enumerate(rel) if x == r]
                t, f = [k for k in at if gold[k]], [k for k in at if not gold[k]]
                relations.append({"part": part, "system": n, "property_id": r[0], "direction": r[1], "wording": wording.get(r[0], ""),
                                  "instances": size[r], "run_accepted": run[r], **({"templates": state(r)} if state else {}),
                                  "true_items": len(t), "true_accepted": int(accepted[n][t].sum()) if t else 0, "wrong_items": len(f),
                                  "wrong_accepted": int(accepted[n][f].sum()) if f else 0,
                                  "wrong_instances": round(float(sum(weight[k] for k in f if accepted[n][k]))),
                                  "missed_instances": round(float(sum(weight[k] for k in t if not accepted[n][k])))})
            alone = defaultdict(lambda: [0, 0, 0, 0])
            for k, i in enumerate(chosen):
                score, ok, rows, _ = decided[n][where[i]]
                for template, entail in {x[2]: x[0] for x in rows}.items():
                    cell = alone[(*rel[k], template)]
                    cell[0 if gold[k] else 2] += 1
                    cell[1 if gold[k] else 3] += reaches(entail, tau[n])
                if ok != bool(gold[k]):
                    inst = by_key[where[i]]
                    errors.append({"part": part, "system": n, "item_id": i, "error": "wrong" if ok else "missed", "score": round(score, 6), "tau": tau[n],
                                   "weight": round(float(weight[k]), 2), "reason": labels[i]["reason"], "borderline": i in borderline,
                                   "root": inst["root"], "subject": inst["subject"], "predicate": inst["predicate"], "object": inst["object"],
                                   "direction": rel[k][1], "topic": of[k]["topic"], "evidence_type": of[k]["evidence"], "mention": inst["mention"],
                                   "evidence": inst["evidence"], "context": inst.get("context", ""),
                                   "templates": " | ".join(f"{t} [{e:.3f}]" for t, e in {x[2]: x[0] for x in rows}.items())})
            single += [{"part": part, "system": n, "property_id": p, "direction": d, "template": t, "true_items": c[0], "true_accepted_alone": c[1],
                        "wrong_items": c[2], "wrong_accepted_alone": c[3]} for (p, d, t), c in sorted(alone.items())]
            flagged = np.array([i in borderline for i in chosen])
            strip = lambda items: [{x: y for x, y in it.items() if x != "weight"} for it in items]
            marked = [{**it, "flag": bool(f)} for it, f in zip(as_items(n), flagged)]
            for how, some in (("as_labelled", marked), ("left_out", weigh(strip([m for m in marked if not m["flag"]]), population)),
                              ("as_no", [{**m, "gold": m["gold"] and not m["flag"]} for m in marked]),
                              ("as_yes", [{**m, "gold": m["gold"] or m["flag"]} for m in marked])):
                border.append({"part": part, "system": n, "borderline": how, "borderline_items": int(flagged.sum()),
                               "of_these_yes": int((flagged & gold).sum()), **line(some, population)})

    out.mkdir(parents=True, exist_ok=True)
    for name, table in (("systems", main), ("differences", differences), ("groups", groups), ("relations", relations),
                        ("templates", single), ("borderline", border)):
        _write_csv(out / f"{name}.csv", table)
    _write_csv(out / "flips.csv", flips, FLIP_COLUMNS)
    _write_csv(out / "errors.csv", errors, ERROR_COLUMNS)
    summary = {"command": "compare", "final": final, **goldset.counts(shown), "systems": [{**s, "scores": s["scores"].as_posix(), "setting": "/".join(str(x or "none") for x in s["setting"])} for s in systems],
               "without_instance": goldset.gone, "figures": main, "wrong_by_reason": reasons}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return summary
