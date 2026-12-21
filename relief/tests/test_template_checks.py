import pytest

from relief.template_checks import agreement_shares, direction_ok, fill, hypothesis_for, premise_for


def test_direction_rule_rejects_backwards_readings_and_accepts_ties():
    # real scores of the 2026-12-02 smoke test (p_true, p_swapped)
    assert direction_ok(0.998, 0.998)                     # P106 "{subject} is a {object}.": order-blind tie
    assert not direction_ok(0.224, 0.665)                 # P175 "{subject} is a work by {object}.": wrong meaning
    assert not direction_ok(0.171, 0.994)                 # P1346 read backwards
    assert not direction_ok(0.916, 0.927)                 # swapped scores higher
    assert direction_ok(0.994, 0.995, symmetric=True)     # P26 "{subject} is married to {object}."

PROSE = {"evidence_type": "prose", "evidence": "Presley was born in Tupelo, Mississippi.", "context": "",
         "root_is_subject": True, "mention": "Tupelo"}
INFOBOX = {"evidence_type": "infobox", "evidence": "instruments: Vocals; guitar; piano", "context": "",
           "root_is_subject": True, "mention": "guitar"}
FILM = {"evidence_type": "prose", "evidence": "He starred in Jailhouse Rock.", "context": "He moved to Hollywood.",
        "root_is_subject": False, "mention": "Jailhouse Rock"}


def test_fill_and_r5_premises():
    assert fill("{subject} was born in {object}.", "A", "B") == "A was born in B."
    assert premise_for(PROSE, "Elvis Presley") == "Elvis Presley: Presley was born in Tupelo, Mississippi."
    assert premise_for(INFOBOX, "Elvis Presley") == "Elvis Presley's instruments: Vocals; guitar; piano."
    assert premise_for(FILM, "Elvis Presley") == "Elvis Presley: He moved to Hollywood. He starred in Jailhouse Rock."


def test_hypothesis_puts_the_root_label_and_the_surface_form_in_place():
    assert hypothesis_for("{subject} plays the {object}.", INFOBOX, "Elvis Presley") == "Elvis Presley plays the guitar."
    assert hypothesis_for("{object} acts in {subject}.", FILM, "Elvis Presley") == "Elvis Presley acts in Jailhouse Rock."


def test_agreement_shares_against_the_majority():
    shares = agreement_shares({"a": [True, True, False, True], "b": [True, True, False, False],
                               "c": [False, False, True, True]})
    # majority: [T, T, F, T]
    assert shares == {"a": 1.0, "b": 0.75, "c": 0.25}
    assert agreement_shares({}) == {}


def test_top_up_sheet_lists_unreviewed_rows_and_flagged_reviewed_ones():
    from collections import Counter

    from relief.template_checks import flagged_rows, rows_for_sheet

    usage = Counter({("P31", "forward"): 60, ("P279", "inverse"): 30, ("P17", "forward"): 9, ("P1", "forward"): 1})
    reviewed = {("P31", "forward")}
    assert rows_for_sheet(usage, reviewed, set(), 0.99) == ([("P279", "inverse"), ("P17", "forward")], 99)
    flagged = flagged_rows({("P31", "forward"): (60, 0.98), ("P279", "inverse"): (30, 0.0), ("P17", "forward"): (90, 0.5)})
    assert flagged == {("P31", "forward")}                               # 30 instances are too few to judge a row
    assert rows_for_sheet(usage, reviewed, flagged, 0.99)[0][0] == ("P31", "forward")


def test_a_sheet_with_decisions_is_not_overwritten(tmp_path):
    from collections import Counter

    from relief.template_checks import review_sheet

    (tmp_path / "review_sheet.csv").write_text("property_id,direction,decision\nP1,forward,ok\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        review_sheet(None, tmp_path, Counter())
