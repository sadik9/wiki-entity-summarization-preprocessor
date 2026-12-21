import csv
import json
import random

import pytest

from relief.evaluate import choose_tau, curve, decide, evaluate, instance_scores, is_past, metrics, norm_unit, pick_tau, \
    verdict, weigh, weighted_counts


def test_present_only_drops_just_the_past_tense_added_by_review():
    key = {"root": "Q1", "subject": "Q2", "predicate": "P57", "object": "Q1", "unit": "s1"}
    pairs = [{**key, "template": "{object} directed {subject}.", "sets": ["generated", "reviewed"],
              "p_entail": 0.9, "p_contra": 0.0},
             {**key, "template": "{object} was the director of {subject}.", "sets": ["reviewed"],
              "p_entail": 0.8, "p_contra": 0.0},
             {**key, "template": "{object} is the director of {subject}.", "sets": ["reviewed"],
              "p_entail": 0.7, "p_contra": 0.0}]
    present = [t for _, _, t in instance_scores(pairs)[("Q1", "Q2", "P57", "Q1", "s1")]["reviewed_present"]]
    assert present == ["{object} directed {subject}.", "{object} is the director of {subject}."]


@pytest.mark.parametrize("template, past", [
    ("{subject} played for {object}.", True),
    ("{subject} was married to {object}.", True),
    ("{object} was the winner of {subject}.", True),
    ("{subject}'s winner was {object}.", True),
    ("{subject} worked as a {object}.", True),
    ("{subject} plays for {object}.", False),
    ("{subject} is married to {object}.", False),
    ("{object} is the winner of {subject}.", False),
    ("{subject} is known for the work {object}.", False),     # "known" is not after the placeholder
    ("{subject} has the occupation of {object}.", False),
])
def test_is_past(template, past):
    assert is_past(template) is past


def test_norm_unit_drops_comments_like_the_extraction():
    assert norm_unit("ib:infobox writer <!-- see the doc -->|spouse") == "ib:infobox writer|spouse"
    assert norm_unit("s12") == "s12"


def test_decide_and_guard():
    scores = [(0.9, 0.05, "a"), (0.5, 0.6, "b")]
    assert decide(scores, "max", None) == (0.9, -1.0)
    assert decide(scores, "mean", None)[0] == pytest.approx(0.7)
    assert decide(scores, "max", 0.3)[1] == pytest.approx(0.325)    # mean contradiction 0.325 >= 0.3: guarded


def item(stratum, gold, score):
    return {"stratum": stratum, "gold": gold, "score": score, "guarded": -1.0}


def test_metrics_are_weighted_by_stratum():
    # stratum a: 2 sampled of 20 (weight 10); b: 2 of 2 (weight 1)
    items = [item("a", True, 0.9), item("a", False, 0.2), item("b", False, 0.9), item("b", True, 0.1)]
    m = metrics(items, 0.5, {"a": 20, "b": 2})
    assert m["precision"] == pytest.approx(10 / 11) and m["recall"] == pytest.approx(10 / 11)


def test_choose_tau_takes_highest_recall_at_target_precision():
    items = [item("a", True, s) for s in (0.95, 0.9, 0.8, 0.6)] + [item("a", False, s) for s in (0.7, 0.3)]
    # τ <= 0.7 lets the false item at 0.7 in: precision 4/5 = 0.8 < 0.9; τ in (0.7, 0.8] keeps 3 of 4 true items
    assert choose_tau(items, {"a": 6}) == 0.71


POP = {"a": 6}


def test_curve_gives_the_same_numbers_as_metrics():
    rng = random.Random(1)
    items = [item(rng.choice("ab"), rng.random() < 0.6, round(rng.random(), 3)) for _ in range(80)]
    items[3]["guarded"] = 0.7
    population = {"a": 300, "b": 40}
    for tau, p, r in curve(items, population)[::7]:
        m = metrics(items, tau, population)
        assert (p, r) == (pytest.approx(m["precision"]), pytest.approx(m["recall"]))


def test_a_target_reached_with_almost_no_recall_does_not_count():
    items = [item("a", True, 0.95)] + [item("a", True, 0.6)] * 4 + [item("a", False, 0.7)] + [item("a", False, 0.2)] * 4
    assert choose_tau(items, POP) == 0.71                               # precision 1.0 with one of five facts
    tau, reached = pick_tau(items, POP, min_recall=0.5)
    assert not reached and metrics(items, tau, POP)["recall"] == 1.0 and tau > 0.2
    assert pick_tau(items, POP, min_recall=0.0) == (0.71, True)
    assert pick_tau(items, POP, target=0.8, min_recall=0.5)[1]          # users may change the target


def gold_folder(tmp_path, n=20, with_generated=False):
    """n items of one stratum; true ones score 0.9, wrong ones 0.4; the last two are unsure and not labelled."""
    gold, scores = tmp_path / "gold", tmp_path / "scores" / "roberta_full-v1"
    gold.mkdir(parents=True)
    scores.mkdir(parents=True)
    instances = [{"root": f"Q{i}", "subject": f"Q{i}", "predicate": "P1", "object": "Q0", "unit": "s1",
                  "evidence_type": "prose", "mention_source": "link", "multi_predicate": False, "naming": False,
                  "root_is_subject": True, "mention": "m", "evidence": "e", "context": ""} for i in range(1, n + 1)]
    with open(gold / "key.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "root", "subject", "predicate", "object", "unit", "stratum"])
        w.writerows([f"G{i['root']}", i["root"], i["root"], "P1", "Q0", "s1", "prose/link/single/relation"] for i in instances)
    with open(gold / "gold_labels.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "label", "reason", "source"])
        w.writerows([f"GQ{i}", "yes" if i % 2 else "no", "", "A"] for i in range(1, n - 1))
        w.writerow([f"GQ{n - 1}", "unsure", "", "A"])
    sets = ["reviewed"] + (["generated"] if with_generated else [])
    with open(scores / "pairs.jsonl", "w", encoding="utf-8") as f:
        for k, i in enumerate(instances, 1):
            for template, names, p in (("t", sets, 0.9 if k % 2 else 0.4), ("g", ["generic"], 0.5)):
                f.write(json.dumps({**{x: i[x] for x in ("root", "subject", "predicate", "object", "unit")},
                                    "template": template, "sets": names, "p_entail": p, "p_contra": 0.0}) + "\n")
    (scores / "manifest.json").write_text(json.dumps({"model": "FacebookAI/roberta-large-mnli", "bank": "/runs/bank/full-v1"}))
    return gold, instances, scores / "pairs.jsonl"


def test_evaluate_on_a_run_without_generated_set_unsure_and_missing_labels(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    s = evaluate(gold, instances, [pairs], tmp_path / "out", taus=(0.3,), final=True,
                 roots={"Q1": {"infobox_fields": 2, "edges": 500}}, topics={"Q1": "History"})
    assert (s["used"], s["unsure_left_out"], s["not_labelled_yet"]) == (18, 1, 1)
    assert s["primary"][0]["reached"] and 0.4 < s["primary"][0]["tau"] <= 0.9
    assert s["fixed_tau"][0]["verdict"] == "fails" and s["fixed_tau"][0]["recall_ok"] is True
    with open(tmp_path / "out" / "groups.csv", encoding="utf-8") as f:
        assert {r["value"] for r in csv.DictReader(f) if r["group"] == "relation"} == {"P1 forward: g"}
    with open(tmp_path / "out" / "choices.csv", encoding="utf-8") as f:
        choices = list(csv.DictReader(f))
    assert {r["precision_target"] for r in choices} == {"0.8", "0.85", "0.9", "0.95", "fixed τ"}
    assert [(r["precision_target"], r["min_recall"]) for r in choices if r["ours"] == "True"] == [("0.9", "0.5")]
    with open(tmp_path / "out" / "settings.csv", encoding="utf-8") as f:
        assert {r["templates"] for r in csv.DictReader(f)} == {"reviewed", "generic"}
    with open(tmp_path / "out" / "steps.csv", encoding="utf-8") as f:
        rule = {r["unsure"]: r for r in csv.DictReader(f) if r["tau_kind"] == "rule" and r["part"] == "all"}
    assert float(rule["left_out"]["precision"]) == 1.0 > float(rule["as_no"]["precision"])


def test_the_test_part_stays_closed_without_final(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    s = evaluate(gold, instances, [pairs], tmp_path / "out", taus=(0.63,))
    assert "fixed_tau" not in s and not (tmp_path / "out" / "comparisons.csv").exists()
    for name in ("settings", "steps", "choices", "curve", "groups"):
        assert "test" not in (tmp_path / "out" / f"{name}.csv").read_text(encoding="utf-8")
    items = {r["item_id"] for r in csv.DictReader(open(gold / "split.csv", encoding="utf-8")) if r["split"] == "test"}
    assert not items & {r["item_id"] for r in csv.DictReader(open(tmp_path / "out" / "dev_errors.csv", encoding="utf-8"))}


def test_verdict_on_a_fixed_tau():
    def result(right, wrong, rule_tau=0.5, extra=()):
        items = [item("a", True, 0.9)] * right + [item("a", False, 0.9)] * wrong + list(extra)
        return verdict("roberta", "b", 0.63, rule_tau, True, items, {"a": len(items)}, 0.90)

    assert result(30, 0)["verdict"] == "holds"                          # clearly above the target is fine
    assert result(26, 4)["verdict"] == "not refuted"                    # 0.87 with few labels: can't tell
    assert result(260 * 3, 40 * 3)["verdict"] == "fails"                # 0.87 with many labels: clearly below
    missed = result(30, 0, rule_tau=0.3, extra=[item("a", True, 0.4)] * 10)
    assert missed["verdict"] == "fails" and not missed["recall_ok"]     # precise, but misses facts the rule's τ finds


def test_group_results_use_the_weights_of_the_whole_sample():
    # stratum a: 4 items stand for 40, b: 4 for 400. The group has 3 items of a and 1 of b.
    items = [item("a", True, 0.9), item("a", True, 0.9), item("a", False, 0.9), item("a", True, 0.9),
             item("b", True, 0.9), item("b", False, 0.9), item("b", False, 0.9), item("b", True, 0.9)]
    population = {"a": 40, "b": 400}
    group = [i for k, i in enumerate(weigh(items, population)) if k in (0, 1, 2, 5)]
    assert metrics(group, 0.5, population)["precision"] == pytest.approx(20 / 130)
    assert metrics(items, 0.5, population)["precision"] == pytest.approx(230 / 440)
    assert weighted_counts(items, 0.95, population) == (0, 0, 230)


def test_the_closest_tau_does_not_trade_much_recall_for_noise():
    # precision 200/223 = 0.897 at recall 0.8 (τ 0.8), 235/264 = 0.890 at recall 0.94 (τ 0.6): within one point
    items = ([item("a", True, 0.8)] * 200 + [item("a", False, 0.8)] * 23 + [item("a", True, 0.6)] * 35
             + [item("a", False, 0.6)] * 6 + [item("a", True, 0.1)] * 15 + [item("a", False, 0.1)] * 60)
    tau, reached = pick_tau(items, {"a": len(items)}, min_recall=0.5)
    assert not reached and metrics(items, tau, {"a": len(items)})["recall"] == pytest.approx(0.94)


def test_items_without_an_instance_are_counted_but_a_wrong_run_is_refused(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    assert evaluate(gold, instances[1:], [pairs], tmp_path / "out")["without_instance"] == ["GQ1"]
    with pytest.raises(ValueError, match="is it the run"):
        evaluate(gold, instances[8:], [pairs], tmp_path / "out2")


def test_another_setting_can_get_the_detailed_files(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    s = evaluate(gold, instances, [pairs], tmp_path / "out", setting=("generic", "max", None))
    assert s["setting"] == "generic/max/none"
    with pytest.raises(ValueError, match="no scores for the setting"):
        evaluate(gold, instances, [pairs], tmp_path / "out", setting=("generated", "mean", None))


def test_a_fixed_tau_is_always_judged_with_the_setting_it_was_made_for(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    lines = [json.loads(line) for line in pairs.read_text(encoding="utf-8").splitlines()]
    extra = [{**p, "template": "t2", "p_entail": 0.95} for p in lines if p["template"] == "t"]     # makes max accept everything
    pairs.write_text("".join(json.dumps(p) + "\n" for p in lines + extra), encoding="utf-8")
    default = evaluate(gold, instances, [pairs], tmp_path / "a", taus=(0.7,), final=True)
    other = evaluate(gold, instances, [pairs], tmp_path / "b", taus=(0.7,), final=True, setting=("reviewed", "max", None))
    assert default["fixed_tau"] == other["fixed_tau"] and default["fixed_tau"][0]["verdict"] == "holds"
    with open(tmp_path / "b" / "steps.csv", encoding="utf-8") as f:
        rows = {(r["tau_kind"], r["setting"]) for r in csv.DictReader(f)}
    assert rows == {("fixed", "reviewed/mean/none"), ("rule", "reviewed/max/none")}


def test_bank_comparison_is_the_later_bank_minus_the_earlier_one(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    second = tmp_path / "scores" / "roberta_full-v2"
    second.mkdir()
    better = [json.loads(line) for line in pairs.read_text(encoding="utf-8").splitlines()]
    for p in better:
        p["p_entail"] = 0.1 if p["p_entail"] == 0.4 else p["p_entail"]
    (second / "pairs.jsonl").write_text("".join(json.dumps(p) + "\n" for p in better), encoding="utf-8")
    (second / "manifest.json").write_text(json.dumps({"model": "FacebookAI/roberta-large-mnli", "bank": "/runs/bank/full-v2"}))
    evaluate(gold, instances, [pairs, second / "pairs.jsonl"], tmp_path / "o", taus=(0.3,), final=True)
    with open(tmp_path / "o" / "bank_comparison.csv", encoding="utf-8") as f:
        row, = csv.DictReader(f)
    assert (row["bank"], row["minus"]) == ("full-v2", "full-v1") and float(row["precision"]) > 0
