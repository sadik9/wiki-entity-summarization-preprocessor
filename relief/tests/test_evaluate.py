import pytest

from relief.evaluate import choose_tau, decide, instance_scores, is_past, metrics, norm_unit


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
