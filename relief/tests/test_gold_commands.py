"""The commands around the gold set as a user calls them: the closed test part, wrong input, one folder per result, options that arrive."""
import contextlib
import json
import math

import numpy as np
import pytest

from gold_world import fewer_draws, read, write_csv, write_jsonl, write_world
from relief import cli
from relief.cli import main
from relief.evaluate import PRIMARY, candidate, curve, joint_winner, pick_tau, reaches, stability
from relief.label_count import label_count
from relief.stats import difference, seed_set_stats
from relief.summaries import decide_evidence, summarise
from test_evaluate import gold_folder, item
from test_summaries import REL, inst, pair

EVALUATE = ["evaluate", "--gold-dir", "gold", "--instances", "instances.jsonl", "--scores", "scores/roberta_b1/pairs.jsonl", "--min-recall", "0.3"]
COMPARE = ["compare", "--gold-dir", "gold", "--instances", "instances.jsonl", "--system", "A=scores/roberta_b1/pairs.jsonl@0.55"]
COUNT = ["gold", "label-count", "--gold-dir", "gold", "--instances", "instances.jsonl", "--scores", "scores/roberta_b1/pairs.jsonl",
         "--sizes", "60", "--draws", "3"]


@pytest.fixture
def world(tmp_path, monkeypatch):
    write_world(tmp_path / "w")
    fewer_draws(monkeypatch)
    monkeypatch.chdir(tmp_path / "w")
    return tmp_path / "w"


# ---- the closed test part ----

@pytest.mark.parametrize("command", [
    [*EVALUATE, "--scores", "scores/deberta_b2/pairs.jsonl", "--tau", "0.5", "--seeds", "seeds.csv", "--stability"],
    [*EVALUATE, "--setting", "reviewed/max/0.5", "--precision-target", "0.99"],
    [*COMPARE, "--system", "B=scores/deberta_b2/pairs.jsonl@0.6@reviewed/max/0.5", "--seeds", "seeds.csv", "--bank", "b1.tsv",
     "--reference", "reference.jsonl"]])
def test_without_final_nothing_depends_on_a_test_label(tmp_path, monkeypatch, capsys, command):
    """Every test label, reason, note and annotator changed: every byte of the output stays the same. With --final it doesn't."""
    seen = {}
    fewer_draws(monkeypatch)
    for flip in (False, True):
        for final in ([], ["--final"]):
            folder = tmp_path / f"{flip}{final}"
            write_world(folder, flip_test=flip)
            monkeypatch.chdir(folder)
            assert main([*command, *final, "--out", "out"]) == 0
            seen[flip, bool(final)] = {p.name: p.read_bytes() for p in (folder / "out").iterdir()}, capsys.readouterr()
    assert seen[False, False] == seen[True, False] and seen[False, True] != seen[True, True]
    test = {r["item_id"] for r in read(tmp_path / "False[]" / "gold" / "split.csv") if r["split"] == "test"}
    for content in seen[False, False][0].values():
        assert not test & set(content.decode("utf-8").replace('"', ",").replace("\n", ",").split(","))


# ---- wrong input ----

def spoil(name, change):
    """A case that changes a file before the command runs."""
    def go(folder):
        path = folder / name
        if change is None:
            path.unlink()
        else:
            path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
    return go


def rows_of(change):
    return lambda text: "\n".join(change(text.splitlines())) + "\n"


BOTH, ALL = (EVALUATE, COMPARE), (EVALUATE, COMPARE, COUNT)
WRONG = [  # what is wrong, how it's made, the commands, extra arguments, what the message says
    ("no such file", spoil("instances.jsonl", None), ALL, [], "instances.jsonl"),
    ("file cut off", spoil("scores/roberta_b1/pairs.jsonl", lambda t: t[:-30]), ALL, [], "cut off"),
    ("empty scores", spoil("scores/roberta_b1/pairs.jsonl", lambda t: ""), ALL, [], "is empty"),
    ("instances given as scores", spoil("scores/roberta_b1/pairs.jsonl", lambda t: '{"root": "Q1"}\n'), ALL, [], "right file"),
    ("no labels", spoil("gold/gold_labels.csv", lambda t: ""), ALL, [], "no rows"),
    ("a sheet without the column", spoil("gold/gold_labels.csv", lambda t: t.replace("label,", "answer,", 1)), ALL, [], "no column label"),
    ("a label with a typing error", spoil("gold/gold_labels.csv", lambda t: t.replace(",yes,", ",Yes,", 1)), ALL, [], "another label"),
    ("a label for an unknown item", spoil("gold/gold_labels.csv", lambda t: t + "G9999,yes,,A\n"), ALL, [], "aren't in key.csv"),
    ("an item labelled twice", spoil("gold/gold_labels.csv", rows_of(lambda x: x + x[-1:])), ALL, [], "listed twice"),
    ("items in no part", spoil("gold/split.csv", rows_of(lambda x: x[:-3])), ALL, [], "neither dev nor test"),
    ("nothing labelled in dev", spoil("gold/split.csv", lambda t: t.replace(",dev", ",test")), ALL, [], "dev part has no labelled item"),
    ("nothing labelled in test", spoil("gold/split.csv", lambda t: t.replace(",test", ",dev")), BOTH, ["--final"], "test part has no labelled item"),
    ("scores of another run", spoil("scores/roberta_b1/pairs.jsonl", lambda t: t.replace('"Q1"', '"Q901"')), ALL, [], "scores"),
    ("instances of another run", spoil("instances.jsonl", lambda t: t.replace('"root": "Q', '"root": "Q9')), ALL, [], "is it the run"),
    ("seeds without categories", spoil("seeds.csv", lambda t: t.replace("categories", "x")), BOTH, ["--seeds", "seeds.csv"], "no column categories"),
    ("a bank that is none", spoil("b1.tsv", lambda t: "a\tb\n1\t2\n"), (COMPARE,), ["--bank", "b1.tsv"], "no template bank"),
    ("three banks", None, (COMPARE,), ["--bank", "b1.tsv"] * 3, "--bank"),
    ("an empty reference", spoil("reference.jsonl", lambda t: ""), (COMPARE,), ["--reference", "reference.jsonl"], "is empty"),
    ("the same name twice", None, (COMPARE,), COMPARE[-2:], "the same name"),
    ("the same run twice", None, (EVALUATE,), ["--scores", "scores/roberta_b1/pairs.jsonl"], "second --scores"),
    *[(f"{x} without a baseline", spoil("scores/roberta_b1/pairs.jsonl", lambda t: t.replace('"reviewed", "generated"', '"reviewed"').replace(
        '"sets": ["generated"]', '"sets": ["generic"]')), commands, extra, message)
      for x in ("generated", "reviewed_present") for commands, extra, message in (
          ((COUNT,), ["--templates", x], "--baseline-bank"), ((EVALUATE,), ["--setting", f"{x}/mean/none"], "no scores for the setting"),
          ((COMPARE,), ["--system", f"B=scores/roberta_b1/pairs.jsonl@0.5@{x}/mean/none"], "--baseline-bank"))],
]


@pytest.mark.parametrize("command, spoiled, extra, message", [
    pytest.param(c, spoiled, extra, message, id=f"{c[0]}: {name}") for name, spoiled, commands, extra, message in WRONG for c in commands])
def test_wrong_input_gets_a_message_and_leaves_nothing_behind(world, capsys, command, spoiled, extra, message):
    if spoiled:
        spoiled(world)
    out = [] if command is COUNT else ["--out", "out"]
    assert main([*command, *extra, *out]) == 1
    printed = capsys.readouterr()
    assert message in printed.err and printed.err.startswith(f"relief {command[0]}: ") or message in printed.err.splitlines()[-1]
    assert not printed.out and not (world / "out").exists()


@pytest.mark.parametrize("arguments", [
    [*EVALUATE, "--tau", "63"], [*EVALUATE, "--tau", "nan"], [*EVALUATE, "--precision-target", "90"], [*EVALUATE, "--min-recall", "-1"],
    [*COUNT, "--draws", "0"], [*COUNT, "--sizes", "-3"], [*COUNT, "--precision-target", "90"],
    ["summarise", "--run-id", "r", "--bank", "b", "--tau", "63"], ["summarise", "--run-id", "r", "--bank", "b", "--tau", "0.5", "--variant", ""],
    ["summarise", "--run-id", "r", "--bank", "b", "--tau", "0.5", "--variant", "../x"], ["stats", "--run-id", "r", "--minus", "../x"]])
def test_impossible_values_are_refused(capsys, arguments):
    with pytest.raises(SystemExit) as stopped:
        main([*arguments, *(["--out", "out"] if arguments[0] == "evaluate" else [])])
    assert stopped.value.code == 2 and "argument" in capsys.readouterr().err


@pytest.mark.parametrize("system", ["A=p@63", "A=p@-1", "A=p@nan", "A=p@0.5@reviewed/mean/7", "A=p@0.5@reviewed/mean/nan"])
def test_a_system_needs_possible_values(system):
    from relief.compare import parse_system
    with pytest.raises(ValueError, match="between 0 and 1"):
        parse_system(system)


def test_a_path_may_contain_an_at_sign():
    from relief.compare import parse_system
    s = parse_system("A=C:/runs@home/pairs.jsonl@0.5@generated/max/none")
    assert (s["scores"].as_posix(), s["tau"], s["setting"]) == ("C:/runs@home/pairs.jsonl", 0.5, ("generated", "max", None))
    assert parse_system("A=C:/runs@home/pairs.jsonl@0.5")["setting"] == PRIMARY


# ---- one folder per result ----

def test_a_result_is_not_overwritten_by_another_kind_of_result(world, capsys):
    assert main([*EVALUATE, "--out", "e"]) == main([*COMPARE, "--out", "c"]) == 0
    for command, folder in ((EVALUATE, "c"), (COMPARE, "e")):
        before = {p.name: p.read_bytes() for p in (world / folder).iterdir()}
        assert main([*command, "--out", folder]) == 1 and "another --out" in capsys.readouterr().err
        assert before == {p.name: p.read_bytes() for p in (world / folder).iterdir()}
    for command, folder in ((EVALUATE, "e"), (COMPARE, "c")):
        assert main([*command, "--out", folder]) == main([*command, "--final", "--out", folder]) == 0
        capsys.readouterr()
        assert main([*command, "--out", folder]) == 1 and "--final" in capsys.readouterr().err       # keeps the figures of the test part
    old = world / "old"                                                                             # written before `command` was in the file
    old.mkdir()
    (old / "summary.json").write_text(json.dumps({"final": False, "systems": []}))
    assert main([*EVALUATE, "--out", "old"]) == 1


def test_a_table_without_rows_still_has_its_columns(tmp_path):
    from relief.compare import compare, parse_system
    gold, instances, pairs = gold_folder(tmp_path)                                                  # everything decided right
    s = compare(gold, instances, [parse_system(f"A={pairs}@0.63")], tmp_path / "o")
    assert (tmp_path / "o" / "flips.csv").read_text(encoding="utf-8").startswith("part,from,to,effect,item_id")
    assert (tmp_path / "o" / "errors.csv").read_text(encoding="utf-8").startswith("part,system,item_id,error")
    parts = {r["item_id"]: r["split"] for r in read(gold / "split.csv")}
    assert (s["unsure_left_out"], s["not_labelled_yet"]) == (int(parts["GQ19"] == "dev"), int(parts["GQ20"] == "dev"))


# ---- the τ rule ----

def test_with_equal_recall_the_higher_precision_wins_for_one_setting_as_for_all():
    items = [item("a", True, 0.9)] * 18 + [item("a", False, 0.6)] * 2 + [item("a", False, 0.1)] * 5
    found = joint_winner({"x": curve(items, {"a": 25})})
    assert pick_tau(items, {"a": 25}) == (found[1], found[4]) == (0.61, True) and found[2] == found[3] == 1.0
    assert joint_winner({"a": [(0.5, 0.905, 0.6)]})[4] and not joint_winner({"a": [(0.5, 0.895, 0.6)]})[4]


def test_the_winner_has_one_tau_in_every_file(tmp_path):
    """Target not reached. The rule for "reviewed" alone trades 0.839 for 0.833 and more recall; over all settings together
    0.833 is more than a point below the best one (generic, 0.847), so "reviewed" wins with τ 0.81. This τ must be in every file."""
    world = tmp_path / "w"
    gold, instances, pairs = gold_folder(world, n=502)
    plan = ([("yes", 0.81, 0.9)] * 100 + [("yes", 0.81, 0.1)] * 20 + [("yes", 0.80, 0.1)] * 20 + [("yes", 0.05, 0.1)] * 60
            + [("no", 0.81, 0.9)] * 18 + [("no", 0.81, 0.1)] * 5 + [("no", 0.80, 0.1)] * 5 + [("no", 0.05, 0.1)] * 272)
    truth = {f"Q{k}": p for k, p in enumerate(plan, 1)}                                             # Q501 and Q502 stay unlabelled
    write_csv(gold / "split.csv", [{"item_id": f"GQ{k}", "split": "dev"} for k in range(1, 503)])
    write_csv(gold / "gold_labels.csv", [{"item_id": f"G{q}", "label": p[0], "reason": "", "source": "A"} for q, p in truth.items()])
    scores = [json.loads(x) for x in pairs.read_text(encoding="utf-8").splitlines()]
    write_jsonl(pairs, [{**p, "p_entail": truth.get(p["root"], (0, 0, 0))[1 if p["template"] == "t" else 2]} for p in scores])
    write_jsonl(world / "instances.jsonl", instances)
    assert main(["evaluate", "--gold-dir", str(gold), "--instances", str(world / "instances.jsonl"), "--scores", str(pairs), "--min-recall", "0.4",
                 "--setting", "reviewed/max/none", "--out", str(world / "o")]) == 0
    s = json.loads((world / "o" / "summary.json").read_text(encoding="utf-8"))
    table = {n: read(world / "o" / f"{n}.csv") for n in ("settings", "steps", "choices", "groups")}
    first, alone = table["settings"][0], next(r for r in table["settings"] if (r["templates"], r["aggregation"], r["guard"]) == ("reviewed", "mean", "none"))
    assert s["winner"] == {"setting": "roberta/full-v1/reviewed/max/none", "tau": 0.81, "dev_precision": 0.8392, "dev_recall": 0.6, "reached": False}
    assert (first["templates"], first["aggregation"], first["tau"]) == ("reviewed", "max", "0.81")
    assert (alone["tau"], alone["dev_recall"]) == ("0.06", "0.7")                                    # the lowest τ that decides like 0.80
    assert s["best_on_dev"]["tau"] == s["primary"][0]["tau"] == 0.81
    assert {r["tau"] for n in ("steps", "groups") for r in table[n]} == {r["tau"] for r in table["choices"] if r["ours"] == "True"} == {"0.81"}


def test_a_score_equal_to_tau_is_accepted_whatever_the_float_says():
    values, tau = (0.619019, 0.544461), 0.58174                                                     # their mean, but not as floats
    mean = sum(values) / 2
    assert mean < tau and reaches(mean, tau) and not reaches(tau - 1e-6, tau) and candidate(mean) == tau
    i = inst("Q1", "P19", "Q5")
    evidence, = decide_evidence([i], [pair(i, f"t{k}", v) for k, v in enumerate(values)], {}, "reviewed", "mean", tau)
    assert evidence["accepted"]


def test_stability_judges_on_the_other_half_and_keeps_the_strata():
    gold = [k % 3 > 0 for k in range(90)]
    perfect = {"x": np.array([0.9 if g else 0.1 for g in gold])}
    s = stability(perfect, ["a"] * 90, [1] * 90, gold, 0.9, 0.5, 5, 20)
    assert s["on_the_other_half"] == {"precision": 1.0, "recall": 1.0}
    # every stratum is all alike, so a sample that keeps the strata is always the same: x has 10 right and 1 wrong fact, y misses 2
    strata, gold = ["a"] * 8 + ["b"] * 2 + ["c"], [True] * 10 + [False]
    both = {"x": np.array([0.9] * 11), "y": np.array([0.9] * 8 + [0.1] * 3)}
    assert stability(both, strata, [1] * 11, gold, 0.9, 0.5, 60, 2)["wins"] == {"x": 60}
    s = stability({"x": np.array([0.9, 0.8, 0.2, 0.1])}, ["a"] * 4, [1] * 4, [True, False, False, False], 0.9, 0.5, 5, 40)
    assert not any(isinstance(v, float) and math.isnan(v) for part in s.values() if isinstance(part, dict) for v in part.values())


# ---- label-count ----

def test_label_count_uses_a_part_of_the_drawn_items_and_judges_on_all_labels(world, monkeypatch):
    import relief.label_count as module
    from relief.csvio import read_jsonl
    from relief.evaluate import load_gold
    found, drawn = [], []

    def listen(items, *rest):
        drawn.append(len({id(i) for i in items}))
        found.append(pick_tau(items, *rest)[0])
        return pick_tau(items, *rest)

    monkeypatch.setattr(module, "pick_tau", listen)
    instances = read_jsonl("instances.jsonl")
    row, = label_count(world / "gold", instances, world / "scores/roberta_b1/pairs.jsonl", [117], 40, 0.7, 0.3)
    labels = [r["label"] for r in read(world / "gold" / "gold_labels.csv")]
    settled = sum(x != "unsure" for x in labels)
    assert max(drawn) < 0.5 * settled                                          # 63% of the items are drawn at least once, 60% of these choose τ
    taus = sorted(t for t in found if t is not None)
    assert row["tau"] == [round(taus[int(share * (len(taus) - 1))], 4) for share in (0.05, 0.95)] and taus[0] < taus[-1]
    # judged on all labels: the reported figures are points of the curve of the whole set
    from relief.evaluate import decide, instance_scores, metrics
    gold = load_gold(world / "gold", instances, True)
    scored = instance_scores(read_jsonl("scores/roberta_b1/pairs.jsonl"))
    items = [{"stratum": gold.key[i]["stratum"], "gold": gold.labels[i]["label"] == "yes", "guarded": -1.0,
              "score": decide(scored[gold.where[i]]["reviewed"], "mean", None)[0]} for i in gold.used if gold.labels[i]["label"] != "unsure"]
    assert len(items) == settled
    points = {round(metrics(items, t, gold.population)["precision"], 4) for t in taus}
    assert set(row["precision"]) <= points


# ---- options arrive where they belong ----

class NoDatabase:
    def cursor(self):
        raise AssertionError("the database was touched")


def test_every_option_arrives(world, monkeypatch):
    called = {}

    def catch(name, result):
        return lambda *a, **k: called.update({name: (a, k)}) or result

    monkeypatch.setattr("relief.db.pg_connect", lambda settings: contextlib.nullcontext("pg"))
    monkeypatch.setattr("relief.relations.load", lambda pg, runs: "relations")
    monkeypatch.setattr("relief.summaries.summarise", catch("summarise", {}))
    monkeypatch.setattr("relief.stats.seed_set_stats", catch("stats", {}))
    monkeypatch.setattr("relief.label_count.label_count", catch("count", []))
    monkeypatch.setattr("relief.evaluate.evaluate", catch("evaluate", {}))
    monkeypatch.setattr("relief.compare.compare", catch("compare", {"figures": []}))
    base = ["summarise", "--run-id", "r", "--bank", "b", "--tau", "0.7"]
    assert main([*base, "--no-db", "--templates", "reviewed_present", "--aggregation", "max", "--model", "deberta"]) == 0
    k = called["summarise"][1]
    assert (k["write_db"], k["templates"], k["aggregation"], k["model"], k["tau"], k["variant"]) == (False, "reviewed_present", "max", "deberta", 0.7, None)
    assert main([*base, "--variant", "C"]) == 0 and called["summarise"][1]["variant"] == "C" and called["summarise"][1]["write_db"]
    assert main(["stats", "--run-id", "r", "--variant", "C", "--minus", "B"]) == 0 and called["stats"][0][2:] == ("C", "B")
    assert main([*COUNT, "--templates", "generated", "--aggregation", "max", "--precision-target", "0.8", "--min-recall", "0.4"]) == 0
    assert called["count"][0][3:] == ([60], 3, 0.8, 0.4, "generated", "max")
    for final in (False, True):
        assert main([*EVALUATE, "--tau", "0.6", "--stability", "--out", "o", "--setting", "generic/max/0.5", *["--final"] * final]) == 0
        assert called["evaluate"][0][4:8] == (0.9, 0.3, (0.6,), final) and called["evaluate"][0][-2:] == (("generic", "max", 0.5), True)
        assert main([*COMPARE, "--out", "o", "--borderline-word", "Doubt", *["--final"] * final]) == 0
        assert called["compare"][0][4] is final and called["compare"][0][-1] == "doubt"


def test_an_error_of_the_other_commands_keeps_its_traceback(monkeypatch):
    def fail(*a):
        raise ValueError("a bug")
    monkeypatch.setattr(cli, "_check", fail)
    with pytest.raises(ValueError, match="a bug"):
        main(["check"])


# ---- summarise and stats ----

@pytest.fixture
def scored_run(tmp_path):
    run, bank = tmp_path / "run", tmp_path / "b1"
    (run / "scores" / "roberta_b1").mkdir(parents=True)
    bank.mkdir()
    (bank / "bank.tsv").write_text("template_id\tproperty_id\tdirection\ttemplate\tsource\nP19:f:1\tP19\tforward\tt1\tgenerated\n")
    i = inst("Q1", "P19", "Q5")
    write_jsonl(run / "instances.jsonl", [i])
    write_jsonl(run / "scores/roberta_b1/pairs.jsonl", [pair(i, "t1", 0.7), pair(i, "g", 0.6, sets=("generic",))])
    (run / "scores/roberta_b1/manifest.json").write_text(json.dumps({"dtype": "float32"}))
    return run, bank


@pytest.mark.parametrize("templates", ["generated", "reviewed_present"])
def test_a_ground_truth_is_never_replaced_by_templates_the_run_was_not_scored_with(scored_run, templates):
    run, bank = scored_run
    summarise(None, run, bank, REL, "c", tau=0.63, write_db=False)
    before = (run / "summaries" / "summaries.tsv").read_bytes()
    with pytest.raises(ValueError, match="--baseline-bank"):
        summarise(NoDatabase(), run, bank, REL, "c", tau=0.63, templates=templates)
    assert (run / "summaries" / "summaries.tsv").read_bytes() == before and b"P19" in before
    write_jsonl(run / "instances.jsonl", [inst("Q2", "P19", "Q5", root="Q2")])                       # scores of another run
    with pytest.raises(ValueError, match="another run"):
        summarise(NoDatabase(), run, bank, REL, "c", tau=0.63)
    assert (run / "summaries" / "summaries.tsv").read_bytes() == before


def test_a_fact_stated_the_other_way_round_is_not_gone():
    old = {("Q1", "Q1", "P361", "Q2"): set(), ("Q1", "Q1", "P31", "Q3"): set()}
    new = {("Q1", "Q1", "P527", "Q2"): {("Q1", "Q1", "P361", "Q2")}, ("Q1", "Q1", "P31", "Q4"): set()}
    d = difference(new, old, {})
    assert (d["facts_in_both"], d["facts_gone"], d["facts_new"]) == (1, 1, 1) and d["top_predicates_gone"] == [("P31", 1)]
    d = difference(old, new, {})                                                                     # and the same from the other side
    assert (d["facts_in_both"], d["facts_gone"], d["facts_new"]) == (1, 1, 1)


def test_minus_and_warnings_belong_to_the_variant(tmp_path):
    write_jsonl(tmp_path / "roots.jsonl", [{"root": "Q1"}])
    write_jsonl(tmp_path / "instances.jsonl", [{"root": "Q1", "subject": "Q1", "predicate": "P1", "object": "Q5", "in_original_gt": False}])
    (tmp_path / "seeds.csv").write_text("qid,seed_sets\nQ1,V\n")
    # equally frequent relations come in a fixed order, P1 to P9 before the rest
    for name, facts, accepted in (("", 1, 50), ("B", 1, 50), ("C", 12, 0)):
        folder = tmp_path / "summaries" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "summaries.tsv").write_text("root\tsubject\tpredicate\tobject\tcollapsed_from\tbest_per_pair\n" + "".join(
            f"Q1\tQ1\tP{k}\tQ{k}\t\tTrue\n" for k in range(1, facts + 1)))
        (folder / "acceptance.csv").write_text(f"property_id,direction,instances,accepted,share\nP7,forward,100,{accepted},{accepted / 100}\n")
    s = seed_set_stats(tmp_path, tmp_path / "seeds.csv", "C", "B")
    assert (s["minus"]["facts_new"], s["minus"]["facts_gone"], s["minus"]["roots_that_reach_the_minimum"]) == (11, 0, ["Q1"])
    assert s["warnings"]["nearly_nothing_accepted"] == ["P7 forward: 0 of 100"]
    assert [p for p, _ in s["minus"]["top_predicates_new"]] == sorted(f"P{k}" for k in range(2, 13))[:10]
