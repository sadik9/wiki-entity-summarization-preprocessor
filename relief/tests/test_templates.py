from relief.templates import PropertyInfo, bank_rows, format_issue, generic_template, parse_answer, prompt_for

P19 = PropertyInfo("P19", "place of birth", "birth location of a person", ["birthplace", "born in"],
                   [("Elvis Presley", "Tupelo")])


def test_format_checks_catch_the_errors_seen_in_the_27b_test():
    assert format_issue("{subject} was born in {object}.", "forward") is None
    assert format_issue("{object} is the birthplace of {subject}.", "inverse") is None
    # real outputs of the 2026-12-02 test run, filed under the wrong direction
    assert format_issue("{subject} was born in {object}.", "inverse") == "wrong_start"
    assert format_issue("{object} is a cast member of {subject}.", "forward") == "wrong_start"
    assert format_issue("{subject} was born in {object}", "forward") == "no_period"
    assert format_issue("{subject} was born in {subject}.", "forward") == "placeholders"
    assert format_issue("{subject} was born in {object} in {year}.", "forward") == "unknown_placeholder"
    assert format_issue("{subject} was born in {object}. It is a city.", "forward") == "several_sentences"
    assert format_issue("{subject} was born in {object} in 1935.", "forward") == "digits"


def test_parse_answer_takes_the_json_object():
    assert parse_answer('Sure: {"forward": ["a"], "inverse": ["b", " "]} done') == {"forward": ["a"], "inverse": ["b"]}
    assert parse_answer("no json here") is None


def test_bank_rows_flag_duplicates_and_add_the_generic_fallback():
    rows = bank_rows(P19, {"forward": ["{subject} was born in {object}.", "{subject} was born in {object}."],
                           "inverse": ["{object} is where {subject} was born."]})
    assert [r["format_issue"] for r in rows] == ["", "duplicate", "", ""]
    assert rows[-1]["source"] == "generic" and rows[-1]["template"] == "{subject}'s place of birth is {object}."
    assert rows[0]["template_id"] == "P19:forward:1"
    assert bank_rows(P19, None)[0]["source"] == "generic"          # unparsable answer: fallback only


def test_prompt_shows_metadata_and_examples():
    prompt = prompt_for(P19)
    assert 'Property P19 "place of birth"' in prompt and "born in" in prompt
    assert "- Elvis Presley -[place of birth]-> Tupelo" in prompt
    assert "{subject}" in prompt and "{{" not in prompt
    assert generic_template("spouse") == "{subject}'s spouse is {object}."
    assert "(read: Elvis Presley's place of birth is Tupelo.)" in prompt
    assert "The property describes the subject" in prompt


def test_cached_answers_resume_only_unchanged_prompts(tmp_path):
    import json

    from relief.templates import _sha, cached_answers

    p26 = PropertyInfo("P26", "spouse", "", [], [])
    prompts = [prompt_for(P19), prompt_for(p26)]
    cache = tmp_path / "answers_cache.jsonl"
    cache.write_text(json.dumps({"property_id": "P19", "prompt_sha256": _sha(prompts[0]), "answer": "A19"}) + "\n"
                     + json.dumps({"property_id": "P26", "prompt_sha256": "old prompt", "answer": "stale"}) + "\n"
                     + '{"property_id": "P5', encoding="utf-8")                     # line cut off by a crash
    answers, todo = cached_answers(cache, [P19, p26], prompts)
    assert answers == ["A19", ""] and todo == [1]
    assert cached_answers(tmp_path / "missing.jsonl", [P19], prompts[:1]) == ([""], [0])


def test_generic_reads_verb_phrase_labels_straight():
    assert generic_template("participant in") == "{subject} is participant in {object}."
    assert generic_template("influenced by") == "{subject} is influenced by {object}."
    assert generic_template("place of birth") == "{subject}'s place of birth is {object}."
    assert generic_template("winner") == "{subject}'s winner is {object}."
