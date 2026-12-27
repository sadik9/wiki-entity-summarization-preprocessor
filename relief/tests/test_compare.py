import csv
import json

import numpy as np
import pytest

from relief.compare import compare, parse_system, template_state
from relief.evaluate import PRIMARY, auc, auc_same_relation, best_precision, candidate, joint_winner, reaches, stability
from relief.stats import acceptance_warnings, difference
from relief.summaries import acceptance, rows_of_set
from test_evaluate import gold_folder


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_a_system_is_a_run_with_a_threshold_and_a_setting():
    s = parse_system(r"C=C:\runs\scores\pairs.jsonl@0.99215@reviewed_present/max/0.5")
    assert (s["name"], str(s["scores"]), s["tau"]) == ("C", r"C:\runs\scores\pairs.jsonl", 0.99215)
    assert s["setting"] == ("reviewed_present", "max", 0.5) and parse_system("A=p.jsonl@0.63")["setting"] == PRIMARY
    for wrong in ("p.jsonl@0.63", "A=p.jsonl", "A=p.jsonl@high", "A=p.jsonl@0.5@reviewed", "original=p.jsonl@0.5", "A=p.jsonl@0.5@old/mean/none"):
        with pytest.raises(ValueError, match="--system"):
            parse_system(wrong)


def test_a_true_candidate_that_scores_higher_counts_by_weight():
    assert auc([0.9, 0.5, 0.5, 0.1], [1, 1, 1, 1], [True, True, False, False]) == pytest.approx(3.5 / 4)
    assert auc([0.9, 0.1, 0.5], [3, 1, 1], [True, True, False]) == pytest.approx(0.75)
    assert auc([0.9], [1], [True]) is None
    # between relations the order is right, within them it's reversed
    score, gold = [0.8, 0.9, 0.1, 0.2], [True, False, True, False]
    assert auc_same_relation(score, [1] * 4, gold, ["a", "a", "b", "b"]) == 0.0 and auc(score, [1] * 4, gold) == 0.25


def test_a_threshold_never_leaves_out_its_own_item():
    for score in (0.8620766666666667, 0.992155, 0.63, 0.1 + 0.2, 1.0, 1e-9):
        assert reaches(score, candidate(score)) and score - candidate(score) < 1.1e-6
    assert candidate(0.992155) == 0.992155


def test_the_rule_between_settings_takes_recall_within_one_point_of_the_best_precision():
    settings = {"a": [(0.9, 0.84, 0.51), (0.8, 0.835, 0.55)], "b": [(0.7, 0.833, 0.60), (0.6, 0.80, 0.70)]}
    assert joint_winner(settings) == ("b", 0.7, 0.833, 0.60, False)
    settings["c"] = [(0.5, 0.91, 0.52), (0.99, 1.0, 0.10)]                       # reaches the target, although with less recall
    assert joint_winner(settings) == ("c", 0.5, 0.91, 0.52, True)
    assert joint_winner({"a": [(0.9, 0.95, 0.2)]}) is None
    assert best_precision(settings["b"], 0.65) == 0.80 and best_precision(settings["b"], 0.9) is None


def test_a_choice_made_on_the_same_items_looks_better_than_it_is():
    rng = np.random.default_rng(1)
    gold = rng.random(200) < 0.5
    settings = {f"noise{k}": rng.random(200) for k in range(8)}                  # no setting is any good
    s = stability(settings, ["a"] * 200, np.ones(200), gold, 0.90, 0.10, resamples=20, halves=20)
    assert sum(s["wins"].values()) == 20 and len(s["wins"]) > 1
    assert s["on_the_half_it_was_chosen_on"]["precision"] > s["on_the_other_half"]["precision"] + 0.05


def second_run(tmp_path, pairs):
    """The same run with other scores: item 1 (true) is lost, item 2 (wrong) let in."""
    folder = tmp_path / "scores" / "roberta_full-v2"
    folder.mkdir()
    lines = [json.loads(x) for x in pairs.read_text(encoding="utf-8").splitlines()]
    for p in lines:
        if p["template"] == "t" and p["root"] in ("Q1", "Q2"):
            p["p_entail"] = 0.2 if p["root"] == "Q1" else 0.95
    (folder / "pairs.jsonl").write_text("".join(json.dumps(p) + "\n" for p in lines), encoding="utf-8")
    return folder / "pairs.jsonl"


def test_compare_finds_what_changes_between_two_systems(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    for i in instances:
        i["in_original_gt"] = i["root"] in ("Q1", "Q2")
    (gold / "annotator_A.csv").write_text("item_id,note\nGQ1,Borderline: hardly\nGQ2,\n", encoding="utf-8")
    systems = [parse_system(f"A={pairs}@0.63"), parse_system(f"B={second_run(tmp_path, pairs)}@0.63")]
    compare(gold, instances, systems, tmp_path / "o", final=True, topics={"Q1": "History"}, reference=[])
    a, b, original = [r for r in rows(tmp_path / "o" / "systems.csv") if r["part"] == "all"]
    assert (a["precision"], a["recall"], a["wrong_accepted"], a["auc"]) == ("1.0", "1.0", "0.0", "1.0")
    assert original["system"] == "original" and original["accepted"] == "2" and (b["accepted"], b["run_accepted"]) == (a["accepted"], a["run_accepted"])
    d = next(r for r in rows(tmp_path / "o" / "differences.csv") if (r["part"], r["system"], r["minus"]) == ("all", "B", "A"))
    assert (d["true_found"], d["true_lost"], d["wrong_let_in"], d["wrong_removed"]) == ("0", "1", "1", "0") and float(d["recall"]) < 0
    assert {(r["item_id"], r["effect"]) for r in rows(tmp_path / "o" / "flips.csv") if r["part"] == "all"} == {("GQ1", "true rejected"), ("GQ2", "wrong accepted")}
    assert {(r["item_id"], r["error"]) for r in rows(tmp_path / "o" / "errors.csv") if r["part"] == "all"} == {("GQ1", "missed"), ("GQ2", "wrong")}
    border = {r["borderline"]: r for r in rows(tmp_path / "o" / "borderline.csv") if (r["part"], r["system"]) == ("all", "A")}
    assert border["as_no"]["precision"] < border["as_labelled"]["precision"] and int(border["left_out"]["items"]) == int(a["items"]) - 1
    assert {r["value"] for r in rows(tmp_path / "o" / "groups.csv") if r["group"] == "relation_in_reference"} == {"no"}
    alone = next(r for r in rows(tmp_path / "o" / "templates.csv") if (r["part"], r["system"], r["template"]) == ("all", "B", "t"))
    assert int(alone["true_accepted_alone"]) == int(alone["true_items"]) - 1 and alone["wrong_accepted_alone"] == "1"


def test_compare_keeps_the_test_part_closed_without_final(tmp_path):
    gold, instances, pairs = gold_folder(tmp_path)
    compare(gold, instances, [parse_system(f"A={pairs}@0.63")], tmp_path / "o")
    test_items = {r["item_id"] for r in rows(gold / "split.csv") if r["split"] == "test"}
    assert test_items
    for name in ("systems", "groups", "relations", "templates", "errors", "borderline"):
        assert {r["part"] for r in rows(tmp_path / "o" / f"{name}.csv")} <= {"dev"}
    assert not test_items & {r["item_id"] for r in rows(tmp_path / "o" / "errors.csv")}
    with pytest.raises(ValueError, match="is it the same run|is it the run"):
        compare(gold, instances[8:], [parse_system(f"A={pairs}@0.63")], tmp_path / "o2")


def test_state_of_the_templates_between_two_versions(tmp_path):
    def bank(name, lines):
        path = tmp_path / name
        path.write_text("property_id\tdirection\ttemplate\tsource\treviewed\tusable\n" + "".join("\t".join(x) + "\n" for x in lines), encoding="utf-8")
        return path
    old = bank("old.tsv", [("P1", "forward", "a", "reviewed", "True", "True"), ("P2", "forward", "b", "generated", "", "True"),
                           ("P3", "forward", "c", "generated", "", "True"), ("P4", "forward", "d", "generated", "", "True")])
    new = bank("new.tsv", [("P1", "forward", "a", "reviewed", "True", "True"), ("P2", "forward", "b2", "reviewed", "True", "True"),
                           ("P3", "forward", "c", "generated", "True", "True"), ("P4", "forward", "d", "generated", "", "True")])
    state = template_state([old, new])
    assert [state((p, "forward")) for p in ("P1", "P2", "P3", "P4")] == ["reviewed before", "changed in the review", "reviewed now, kept", "not reviewed"]
    assert template_state([old])(("P2", "forward")) == "not reviewed" and template_state([]) is None


def test_reviewed_present_is_the_set_without_the_past_tense_the_review_added():
    p = lambda template, *sets: {"template": template, "sets": list(sets)}
    found = rows_of_set([p("{object} directed {subject}.", "generated", "reviewed"), p("{object} was in {subject}.", "reviewed"),
                         p("{object} is in {subject}.", "reviewed"), p("g", "generic")], "reviewed_present")
    assert [x["template"] for x in found] == ["{object} directed {subject}.", "{object} is in {subject}."]
    assert [x["template"] for x in rows_of_set([p("{object} was in {subject}.", "reviewed"), p("g", "generic")], "reviewed_present")] == ["g"]


def test_relations_that_lose_or_pass_everything_are_named_without_labels():
    inst = lambda p, k: {"root": f"Q{k}", "subject": f"Q{k}", "predicate": p, "object": "Q0", "unit": "s1", "root_is_subject": True}
    instances = [inst("P1", k) for k in range(100)] + [inst("P2", k) for k in range(100)] + [inst("P3", k) for k in range(5)]
    found = acceptance(instances, [{**i, "accepted": i["predicate"] == "P2"} for i in instances])
    assert [(r["property_id"], r["instances"], r["accepted"]) for r in found] == [("P1", 100, 0), ("P2", 100, 100), ("P3", 5, 0)]
    assert acceptance_warnings(found) == {"nearly_nothing_accepted": ["P1 forward: 0 of 100"], "nearly_everything_accepted": ["P2 forward: 100 of 100"]}


def test_facts_and_roots_of_two_variants():
    old = dict.fromkeys([("Q1", "Q1", "P1", f"Q{k}") for k in range(10)] + [("Q2", "Q2", "P1", "Q9")], set())
    new = dict.fromkeys([("Q1", "Q1", "P1", f"Q{k}") for k in range(9)] + [("Q2", "Q2", "P2", f"Q{k}") for k in range(10)], set())
    d = difference(new, old, {"Q1": "Rome"})
    assert (d["facts_in_both"], d["facts_gone"], d["facts_new"]) == (9, 2, 10)
    assert (d["roots_that_lose_it"], d["roots_that_reach_the_minimum"]) == (["Rome"], ["Q2"])
