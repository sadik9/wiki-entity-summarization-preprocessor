from relief.phrasings import PROMPT, field_examples, phrasing_issue


def test_phrasing_format_checks():
    assert phrasing_issue("{root} was born in {value}.") is None
    assert phrasing_issue("{value} is where {root} was born.") == "wrong_start"
    assert phrasing_issue("{root} was born in {value}") == "no_period"
    assert phrasing_issue("{root} was born.") == "placeholders"
    assert phrasing_issue("{root} was born in {value} to {parent}.") == "unknown_placeholder"


def test_field_examples_group_by_normalised_field():
    instances = [
        {"root": "Q1", "unit": "ib:infobox person|birth_place", "evidence_type": "infobox",
         "evidence": "birth place: Tupelo, Mississippi"},
        {"root": "Q2", "unit": "ib:infobox person|birthplace", "evidence_type": "infobox",
         "evidence": "birthplace: Memphis"},
        {"root": "Q1", "unit": "ib:infobox person|birth_place", "evidence_type": "infobox",
         "evidence": "birth place: Tupelo, Mississippi"},
        {"root": "Q1", "unit": "s3", "evidence_type": "prose", "evidence": "He was born in Tupelo."},
    ]
    examples, counts, raw = field_examples(instances)
    key = ("infobox person", "birthplace")
    assert counts[key] == 3
    assert examples[key] == ["Tupelo, Mississippi", "Memphis"]
    assert raw[key] == "birth_place"


def test_prompt_never_names_a_property():
    text = PROMPT.format(template="infobox person", raw_field="birth_place", examples="- Tupelo")
    assert "property" not in text.lower() and "wikidata" not in text.lower()
    assert "{root}" in text and "{value}" in text
