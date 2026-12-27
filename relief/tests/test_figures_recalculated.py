"""The figures of `evaluate` and `compare` against a second calculation in plain Python that shares no code with them."""
import json
from collections import Counter, defaultdict
from fractions import Fraction

import numpy as np
import pytest

from gold_world import IDS, fewer_draws, read, write_world
from relief.cli import main
from relief.compare import Resamples, article_intervals, interval

SYSTEMS = {"A": ("roberta_b1", "0.55", "reviewed/mean/none"), "B": ("deberta_b2", "0.6", "reviewed_present/mean/none"),
           "C": ("deberta_b2", "0.7", "generated/max/0.5")}


def lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f]


class Second:
    """Exact fractions; everything is read from the files."""

    def __init__(self, folder, part="dev"):
        self.instances = lines(folder / "instances.jsonl")
        self.key = {r["item_id"]: r for r in read(folder / "gold" / "key.csv")}
        labels = {r["item_id"]: r for r in read(folder / "gold" / "gold_labels.csv")}
        parts = {r["item_id"]: r["split"] for r in read(folder / "gold" / "split.csv")}
        self.items = [i for i in self.key if labels.get(i, {}).get("label") in ("yes", "no") and part in (parts[i], "all")]
        self.gold = {i: labels[i]["label"] == "yes" for i in self.items}
        self.reason = {i: labels[i]["reason"] for i in self.items}
        self.ids = {i: tuple(self.key[i][x] for x in IDS) for i in self.items}
        self.direction = {tuple(i[x] for x in IDS): "forward" if i["root_is_subject"] else "inverse" for i in self.instances}
        self.size = Counter("/".join((i["evidence_type"], "link" if i["mention_source"] == "link" else "unlinked", "single",
                                      "naming" if i["naming"] else "relation")) for i in self.instances)
        self.weight = self.weights(self.items)
        self.folder, self.cache = folder, {}

    def weights(self, items):
        sampled = Counter(self.key[i]["stratum"] for i in items)
        return {i: Fraction(self.size[self.key[i]["stratum"]], sampled[self.key[i]["stratum"]]) for i in items}

    def scores(self, run, setting):
        """instance -> (score, rejected by the guard, {template: P(entailment)})"""
        if (run, setting) not in self.cache:
            templates, aggregation, guard = setting.split("/")
            rows = defaultdict(list)
            for p in lines(self.folder / "scores" / run / "pairs.jsonl"):
                past = p["template"] == "{subject} was in {object}."                     # the one sentence only the review added
                if templates in p["sets"] or templates == "reviewed_present" and "reviewed" in p["sets"] and not past:
                    rows[tuple(p[x] for x in IDS)].append(p)
            found = {}
            for ids, some in rows.items():
                entail = {p["template"]: Fraction(str(p["p_entail"])) for p in some}
                contra = sum(Fraction(str(p["p_contra"])) for p in some) / len(some)
                score = max(entail.values()) if aggregation == "max" else sum(entail.values()) / len(entail)
                found[ids] = score, guard != "none" and contra >= Fraction(guard), entail
            self.cache[run, setting] = found
        return self.cache[run, setting]

    def accepted(self, system):
        if system == "original":
            original = {tuple(i[x] for x in IDS) for i in self.instances if i["in_original_gt"]}
            return {i for i in self.items if self.ids[i] in original}
        run, tau, setting = SYSTEMS[system]
        scores = self.scores(run, setting)
        return {i for i in self.items if scores[self.ids[i]][0] >= Fraction(tau) and not scores[self.ids[i]][1]}

    def figures(self, accepted, items=None, weight=None, gold=None):
        items, weight, gold = self.items if items is None else items, weight or self.weight, gold or self.gold
        total = lambda some: sum((weight[i] for i in some), Fraction(0))
        right, taken, true = total(i for i in items if gold[i] and i in accepted), total(i for i in items if i in accepted), total(i for i in items if gold[i])
        return right / taken if taken else None, right / true if true else None, taken - right, true - right

    def auc(self, run, setting):
        scores = self.scores(run, setting)
        rank = {i: -1 if scores[self.ids[i]][1] else scores[self.ids[i]][0] for i in self.items}
        yes, no = [i for i in self.items if self.gold[i]], [i for i in self.items if not self.gold[i]]
        won = sum(self.weight[a] * self.weight[b] * (1 if rank[a] > rank[b] else Fraction(1, 2) if rank[a] == rank[b] else 0) for a in yes for b in no)
        return won / sum(self.weight[a] * self.weight[b] for a in yes for b in no)


def same(printed, exact, digits=4):
    if exact is None:
        assert printed == ""
    else:
        assert float(printed) == pytest.approx(float(exact), abs=0.51 * 10 ** -digits)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    folder = tmp_path_factory.mktemp("world")
    write_world(folder)
    f = str(folder)
    systems = [x for n, (run, tau, setting) in SYSTEMS.items() for x in ("--system", f"{n}={f}/scores/{run}/pairs.jsonl@{tau}@{setting}")]
    with pytest.MonkeyPatch.context() as fewer:
        fewer_draws(fewer)
        assert main(["compare", "--gold-dir", f"{f}/gold", "--instances", f"{f}/instances.jsonl", "--seeds", f"{f}/seeds.csv", "--bank",
                     f"{f}/b1.tsv", "--bank", f"{f}/b2.tsv", "--reference", f"{f}/reference.jsonl", *systems, "--out", f"{f}/compare",
                     "--final"]) == 0
        assert main(["evaluate", "--gold-dir", f"{f}/gold", "--instances", f"{f}/instances.jsonl", "--seeds", f"{f}/seeds.csv", "--scores",
                     f"{f}/scores/roberta_b1/pairs.jsonl", "--scores", f"{f}/scores/deberta_b2/pairs.jsonl", "--tau", "0.55", "--stability",
                     "--min-recall", "0.5", "--precision-target", "0.99", "--setting", "reviewed/max/0.5", "--out", f"{f}/evaluate"]) == 0
    return folder


@pytest.mark.parametrize("part", ["dev", "test", "all"])
def test_systems_and_differences(world, part):
    second = Second(world, part)
    tables = {n: [r for r in read(world / "compare" / f"{n}.csv") if r["part"] == part] for n in ("systems", "differences", "flips", "errors")}
    assert [r["system"] for r in tables["systems"]] == ["A", "B", "C", "original"]
    true, wrong = {i for i in second.items if second.gold[i]}, {i for i in second.items if not second.gold[i]}
    for r in tables["systems"]:
        accepted = second.accepted(r["system"])
        p, q, false, missed = second.figures(accepted)
        same(r["precision"], p), same(r["recall"], q), same(r["wrong_instances"], false, 0), same(r["missed_instances"], missed, 0)
        same(r["wrong_accepted"], sum(second.weight[i] for i in wrong & accepted) / sum(second.weight[i] for i in wrong))
        assert (int(r["items"]), int(r["yes"]), int(r["accepted"])) == (len(second.items), len(true), len(accepted))
        if r["system"] in SYSTEMS:
            run, tau, setting = SYSTEMS[r["system"]]
            scores = second.scores(run, setting)
            of_run = [scores[tuple(i[x] for x in IDS)] for i in second.instances]                # a passage listed twice counts twice
            assert int(r["run_accepted"]) == sum(s >= Fraction(tau) and not g for s, g, _ in of_run) and int(r["run_instances"]) == len(of_run)
            assert int(r["run_within_0.01"]) == sum(abs(s - Fraction(tau)) <= Fraction("0.01") for s, _, _ in of_run)
            assert int(r["missed_though_one_template_reaches_tau"]) == sum(
                max(scores[second.ids[i]][2].values()) >= Fraction(tau) for i in true - accepted)
            same(r["auc"], second.auc(run, setting))
            mistakes = {(e["item_id"], e["error"]) for e in tables["errors"] if e["system"] == r["system"]}
            assert mistakes == {(i, "wrong") for i in wrong & accepted} | {(i, "missed") for i in true - accepted}
    assert {(r["system"], r["minus"]) for r in tables["differences"]} == {("A", "original"), ("B", "A"), ("B", "original"), ("C", "A"), ("C", "B"),
                                                                         ("C", "original")}
    for r in tables["differences"]:
        new, old = second.accepted(r["system"]), second.accepted(r["minus"])
        for k, name in enumerate(("precision", "recall")):
            change = second.figures(new)[k] - second.figures(old)[k]
            low, high = json.loads(r[f"{name}_ci95"])
            same(r[name], change)
            assert low < high and low - 0.02 <= float(change) <= high + 0.02
        for name, some in (("true_found", true & new - old), ("true_lost", true & old - new), ("wrong_let_in", wrong & new - old),
                           ("wrong_removed", wrong & old - new)):
            assert int(r[name]) == len(some)
            same(r[f"{name}_instances"], sum(second.weight[i] for i in some), 0)
    assert {(r["from"], r["to"], r["item_id"]) for r in tables["flips"]} == {
        (a, b, i) for a, b in (("A", "B"), ("B", "C")) for i in second.accepted(a) ^ second.accepted(b)}
    reasons = json.loads((world / "compare" / "summary.json").read_text(encoding="utf-8"))["wrong_by_reason"]
    assert reasons[f"{part}/A"] == Counter(second.reason[i] for i in wrong & second.accepted("A"))


def test_groups_relations_templates_and_borderline(world):
    second = Second(world)
    passages = Counter(ids[:4] for ids in {tuple(i[x] for x in IDS) for i in second.instances})
    relation = {i: (second.ids[i][2], second.direction[second.ids[i]]) for i in second.items}
    state = {("P1", "forward"): "reviewed before", ("P2", "forward"): "changed in the review", ("P3", "forward"): "reviewed now, kept",
             ("P4", "inverse"): "not reviewed"}
    root = {i: int(second.ids[i][0][1:]) for i in second.items}
    of = {"passages_of_the_fact": lambda i: "one" if passages[second.ids[i][:4]] == 1 else "several", "templates": lambda i: state[relation[i]],
          "relation_in_reference": lambda i: "no" if relation[i][0] == "P2" else "yes", "infobox": lambda i: "yes" if root[i] % 2 else "no",
          "topic": lambda i: "History" if root[i] % 2 else "Arts", "labelled_by": lambda i: "AB"[int(i[1:]) % 2],
          "edges": lambda i: ("< 1,000", "1,000-9,999", "10,000-99,999", ">= 100,000")[root[i] % 4]}
    seen = set()
    for r in read(world / "compare" / "groups.csv"):
        if r["part"] != "dev" or r["group"] not in of:
            continue
        some = [i for i in second.items if of[r["group"]](i) == r["value"]]
        p, q, false, missed = second.figures(second.accepted(r["system"]), some)
        assert int(r["items"]) == len(some) and some
        same(r["precision"], p), same(r["recall"], q), same(r["wrong_instances"], false, 0), same(r["missed_instances"], missed, 0)
        seen.add((r["group"], r["value"]))
    assert seen == {(g, f(i)) for g, f in of.items() for i in second.items}

    for r in read(world / "compare" / "relations.csv"):
        if r["part"] == "dev":
            accepted, some = second.accepted(r["system"]), [i for i in second.items if relation[i] == (r["property_id"], r["direction"])]
            true, wrong = {i for i in some if second.gold[i]}, {i for i in some if not second.gold[i]}
            assert [int(r[x]) for x in ("true_items", "true_accepted", "wrong_items", "wrong_accepted")] == [
                len(true), len(true & accepted), len(wrong), len(wrong & accepted)]
            same(r["missed_instances"], sum(second.weight[i] for i in true - accepted), 0)
            same(r["wrong_instances"], sum(second.weight[i] for i in wrong & accepted), 0)

    for r in read(world / "compare" / "templates.csv"):
        if r["part"] == "dev":
            run, tau, setting = SYSTEMS[r["system"]]
            entail = {i: second.scores(run, setting)[second.ids[i]][2].get(r["template"]) for i in second.items
                      if relation[i] == (r["property_id"], r["direction"])}
            alone = {i for i, v in entail.items() if v is not None and v >= Fraction(tau)}
            assert int(r["true_accepted_alone"]) == sum(second.gold[i] for i in alone)
            assert int(r["wrong_accepted_alone"]) == sum(not second.gold[i] for i in alone)

    flagged = {i for i in second.items if int(i[1:]) % 9 == 0}
    assert {second.ids[i] and int(i[1:]) % 2 for i in flagged} == {0, 1}                          # notes of both annotators
    for r in read(world / "compare" / "borderline.csv"):
        if r["part"] == "dev" and r["borderline"] != "as_labelled":
            rest = [i for i in second.items if i not in flagged]
            weight, gold = {"left_out": (second.weights(rest), None), "as_no": (None, {i: second.gold[i] and i not in flagged for i in second.items}),
                            "as_yes": (None, {i: second.gold[i] or i in flagged for i in second.items})}[r["borderline"]]
            p, q, _, _ = second.figures(second.accepted(r["system"]), rest if weight else None, weight, gold)
            same(r["precision"], p), same(r["recall"], q)
            assert int(r["borderline_items"]) == len(flagged)


def test_evaluate(world):
    """Precision and recall at every τ of settings.csv; no other τ is better by the rule; the winner's τ is the same everywhere."""
    second, out = Second(world), world / "evaluate"
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    rows = read(out / "settings.csv")
    for r in rows:
        r["name"] = "/".join(("deberta" if "deberta" in r["model"] else "roberta", r["bank"], r["templates"], r["aggregation"], r["guard"]))
    assert len(rows) == 32 and not summary["winner"]["reached"]                  # otherwise the check of the closest τ below means nothing
    points = {}
    for r in rows:
        run = {"roberta": "roberta_b1", "deberta": "deberta_b2"}[r["name"].split("/")[0]]
        setting = f"{r['templates']}/{r['aggregation']}/{r['guard']}"
        scores = second.scores(run, setting)
        at = lambda tau: second.figures({i for i in second.items if scores[second.ids[i]][0] >= tau and not scores[second.ids[i]][1]})[:2]
        same(r["auc"], second.auc(run, setting))
        points[r["name"]] = [x for x in map(at, {scores[second.ids[i]][0] for i in second.items}) if x[0] is not None and x[1] >= Fraction("0.5")]
        assert bool(r["tau"]) == bool(points[r["name"]])                        # no τ keeps half of the facts: the guard rejects too many
        if r["tau"]:
            same(r["dev_precision"], at(Fraction(r["tau"]))[0]), same(r["dev_recall"], at(Fraction(r["tau"]))[1])
    best = max(p for some in points.values() for p, _ in some)
    close = [(q, p, n) for n, some in points.items() for p, q in some if p >= best - Fraction("0.01")]
    q, p, _ = max(close)
    winner, name = summary["winner"], rows[0]["name"]
    assert winner["setting"] == name in {n for *x, n in close if x == [q, p]} and winner["tau"] == float(rows[0]["tau"]) == summary["best_on_dev"]["tau"]
    same(winner["dev_precision"], p), same(winner["dev_recall"], q)
    assert sum(summary["stability"]["wins"].values()) == summary["stability"]["resamples"]
    assert all(n.endswith("/none") or n == name for n in summary["stability"]["wins"])

    # the detailed files follow the guard of --setting
    guarded = next(r for r in rows if r["name"] == "roberta/b1/reviewed/max/0.5")
    scores = second.scores("roberta_b1", "reviewed/max/0.5")
    accepted = {i for i in second.items if scores[second.ids[i]][0] >= Fraction(guarded["tau"]) and not scores[second.ids[i]][1]}
    assert any(scores[second.ids[i]][0] >= Fraction(guarded["tau"]) and scores[second.ids[i]][1] for i in second.items)
    step = next(r for r in read(out / "steps.csv") if (r["bank"], r["tau_kind"], r["unsure"]) == ("b1", "rule", "left_out"))
    assert int(step["accepted"]) == len(accepted)
    assert sum(int(r["accepted"]) for r in read(out / "groups.csv") if (r["bank"], r["tau_kind"], r["group"]) == ("b1", "rule", "topic")) == len(accepted)
    assert {(r["item_id"], r["error"]) for r in read(out / "dev_errors.csv") if r["bank"] == "b1"} == {
        (i, "wrong") for i in accepted if not second.gold[i]} | {(i, "missed") for i in second.items if second.gold[i] and i not in accepted}
    ours = next(r for r in read(out / "choices.csv") if r["bank"] == "b1" and r["ours"] == "True")
    assert ours["tau"] == guarded["tau"] == step["tau"]


def test_intervals():
    assert interval(list(range(1000))) == [25, 974]                                               # 95%: 2.5% on each side
    # items of a stratum are all alike here, so resampling within the strata can't change anything
    items = [{"stratum": s, "weight": w, "gold": g} for s, w, g in (("a", 5, True), ("b", 1, True), ("c", 2, False)) for _ in range(12)]
    a, b = np.array([i["stratum"] == "a" for i in items]), np.array([i["stratum"] != "b" for i in items])
    d = Resamples(items, 200).difference(a, b)                                                    # b also accepts the wrong stratum c
    assert d["precision"] == round(5 / 7 - 1, 4) and d["precision_ci95"] == [d["precision"]] * 2 and d["recall_ci95"] == [0.0, 0.0]
    # an interval for a group comes from that group only
    mixed = [{"stratum": "a", "weight": 1, "gold": k % 2 == 0} for k in range(40)]
    first, everything = np.array([k < 20 and k % 2 == 0 for k in range(40)]), np.ones(40, dtype=bool)
    keep = np.arange(40) < 20
    inside = Resamples(mixed, 200).difference(first, everything, keep)
    assert inside["recall"] == 0.0 and inside["recall_ci95"] == [0.0, 0.0] and Resamples(mixed, 200).difference(first, everything)["recall_ci95"][0] > 0
    # whole articles: in every article three right facts and a wrong one are accepted and two missed, so drawing articles changes nothing
    gold = np.array([True, True, True, False, True, True] * 8)
    accepted = np.array([True, True, True, True, False, False] * 8)
    found = article_intervals(np.ones(48), gold, accepted, [k // 6 for k in range(48)])
    assert found == {"precision_ci95_articles": [0.75, 0.75], "recall_ci95_articles": [0.6, 0.6]}
