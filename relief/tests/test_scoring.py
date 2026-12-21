from relief.scoring import build_pairs, template_sets


def row(pid, direction, template, source, usable=True):
    return {"property_id": pid, "direction": direction, "template": template, "source": source,
            "usable": str(usable)}


BANK = [  # after review: P26 forward fixed (one generated switched off, two reviewed), P19 untouched
    row("P26", "forward", "{subject} is married to {object}.", "generated"),
    row("P26", "forward", "{subject} and {object} are spouses.", "generated", usable=False),
    row("P26", "forward", "{subject} is married to {object}.", "reviewed"),
    row("P26", "forward", "{subject} was married to {object}.", "reviewed"),
    row("P26", "generic", "{subject}'s spouse is {object}.", "generic"),
    row("P19", "forward", "{subject} was born in {object}.", "generated"),
    row("P19", "forward", "{subject}'s place of birth is {object}.", "generic"),
]
BASELINE = [
    row("P26", "forward", "{subject} is married to {object}.", "generated"),
    row("P26", "forward", "{subject} and {object} are spouses.", "generated"),
    row("P19", "forward", "{subject} was born in {object}.", "generated"),
]


def test_template_sets_and_generic_fallback():
    sets = template_sets(BANK, BASELINE)
    assert sets[("P26", "forward")]["reviewed"] == ["{subject} is married to {object}.",
                                                   "{subject} was married to {object}."]
    assert sets[("P26", "forward")]["generated"] == ["{subject} is married to {object}.",
                                                    "{subject} and {object} are spouses."]
    assert sets[("P26", "forward")]["generic"] == ["{subject}'s spouse is {object}."]
    # no inverse templates anywhere: every set falls back to the generic sentence
    assert sets[("P19", "inverse")] == {"reviewed": ["{subject}'s place of birth is {object}."],
                                        "generated": ["{subject}'s place of birth is {object}."],
                                        "generic": ["{subject}'s place of birth is {object}."]}


def test_each_pair_is_scored_once_with_all_its_sets():
    inst = {"root": "Q303", "subject": "Q303", "predicate": "P26", "object": "Q234", "unit": "s3",
            "root_is_subject": True, "evidence_type": "prose", "evidence": "In 1967, Presley married Priscilla.",
            "context": "", "mention": "Priscilla"}
    pairs, missing = build_pairs([inst], {"Q303": "Elvis Presley"}, template_sets(BANK, BASELINE))
    assert missing == []
    by_template = {p["template"]: p for p in pairs}
    assert len(pairs) == 4
    assert by_template["{subject} is married to {object}."]["sets"] == ["generated", "reviewed"]
    assert by_template["{subject} was married to {object}."]["sets"] == ["reviewed"]
    assert by_template["{subject}'s spouse is {object}."]["sets"] == ["generic"]
    assert by_template["{subject} is married to {object}."]["hypothesis"] == "Elvis Presley is married to Priscilla."
    assert by_template["{subject} is married to {object}."]["premise"] == \
        "Elvis Presley: In 1967, Presley married Priscilla."


def test_inverse_instance_puts_the_root_as_object():
    inst = {"root": "Q234", "subject": "Q303", "predicate": "P26", "object": "Q234", "unit": "s1",
            "root_is_subject": False, "evidence_type": "prose", "evidence": "She married Elvis.", "context": "",
            "mention": "Elvis"}
    pairs, _ = build_pairs([inst], {"Q234": "Priscilla Presley"}, template_sets(BANK, BASELINE))
    # no inverse templates in this bank: the generic sentence stands in for all three sets
    assert len(pairs) == 1 and pairs[0]["sets"] == ["generated", "generic", "reviewed"]
    assert pairs[0]["hypothesis"] == "Elvis's spouse is Priscilla Presley."


def test_unknown_property_is_reported():
    inst = {"root": "Q1", "subject": "Q1", "predicate": "P999", "object": "Q2", "unit": "s1", "root_is_subject": True,
            "evidence_type": "prose", "evidence": "x", "context": "", "mention": "y"}
    assert build_pairs([inst], {}, template_sets(BANK, None)) == ([], ["P999"])


def test_scores_are_kept_per_bank_and_old_runs_stay_readable(tmp_path):
    import json

    import pytest

    from relief.scoring import find_scores, scores_name

    assert scores_name("roberta", "/runs/bank/full-v2") == "roberta_full-v2"
    assert scores_name("deberta", "/runs/bank/full-v2", "float16") == "deberta-float16_full-v2"
    old = tmp_path / "scores" / "roberta"
    old.mkdir(parents=True)
    (old / "manifest.json").write_text(json.dumps({"bank": "/runs/bank/full-v1"}))
    assert find_scores(tmp_path, "roberta", "/runs/bank/full-v1") == old
    with pytest.raises(FileNotFoundError, match="full-v1"):
        find_scores(tmp_path, "roberta", "/runs/bank/full-v2")
    (tmp_path / "scores" / "roberta_full-v2").mkdir()
    assert find_scores(tmp_path, "roberta", "/runs/bank/full-v2").name == "roberta_full-v2"
