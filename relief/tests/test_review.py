from relief.review import apply_phrasing_review, apply_template_review


def bank_row(tid, pid, direction, template, source="generated", usable=True):
    return {"template_id": tid, "property_id": pid, "direction": direction, "rank": 1, "template": template,
            "source": source, "format_ok": "True", "format_issue": "", "reviewed": "False", "usable": str(usable)}


BANK = [
    bank_row("P800:forward:1", "P800", "forward", "{subject} is known for the notable work {object}."),
    bank_row("P800:forward:2", "P800", "forward", "{subject} created the notable work {object}."),
    bank_row("P800:generic", "P800", "forward", "{subject}'s notable work is {object}.", source="generic"),
    bank_row("P19:forward:1", "P19", "forward", "{subject} was born in {object}."),
    bank_row("P54:forward:1", "P54", "forward", "{subject} plays for {object}."),
]


def test_fix_replaces_generated_templates_ok_keeps_them_blank_is_untouched():
    sheet = [{"property_id": "P800", "direction": "forward", "decision": "fix",
              "corrected_templates": "{subject} is known for the notable work {object}."},
             {"property_id": "P19", "direction": "forward", "decision": "OK", "corrected_templates": ""},
             {"property_id": "P54", "direction": "forward", "decision": "", "corrected_templates": ""}]
    rows, problems, keys = apply_template_review(BANK, sheet)
    assert problems == [] and keys == {("P800", "forward"), ("P19", "forward")}
    by_id = {r["template_id"]: r for r in rows}
    assert by_id["P800:forward:2"]["usable"] is False and by_id["P800:forward:2"]["reviewed"] is True
    assert by_id["P800:forward:r1"]["source"] == "reviewed" and by_id["P800:forward:r1"]["usable"] is True
    assert by_id["P19:forward:1"]["reviewed"] is True and by_id["P19:forward:1"]["usable"] == "True"
    assert by_id["P54:forward:1"]["reviewed"] == "False"
    assert by_id["P800:generic"]["source"] == "generic"


def test_reimport_replaces_earlier_reviewed_rows_and_generic_disables_generated():
    first, _, _ = apply_template_review(BANK, [{"property_id": "P800", "direction": "forward", "decision": "fix",
                                                "corrected_templates": "{subject} is famous for {object}."}])
    rows, problems, _ = apply_template_review(first, [{"property_id": "P800", "direction": "forward",
                                                      "decision": "generic", "corrected_templates": ""}])
    assert problems == []
    assert not [r for r in rows if r["source"] == "reviewed"]
    assert all(r["usable"] is False for r in rows if r["property_id"] == "P800" and r["source"] == "generated")


def test_invalid_rows_are_reported_with_their_line():
    sheet = [{"property_id": "P800", "direction": "forward", "decision": "maybe", "corrected_templates": ""},
             {"property_id": "P800", "direction": "inverse", "decision": "fix",
              "corrected_templates": "{subject} created {object}."},
             {"property_id": "P19", "direction": "forward", "decision": "fix", "corrected_templates": ""}]
    _, problems, _ = apply_template_review(BANK, sheet)
    assert len(problems) == 3
    assert "line 2" in problems[0] and "unknown decision" in problems[0]
    assert "line 3" in problems[1] and "wrong_start" in problems[1]
    assert "without corrected_templates" in problems[2]


def test_phrasing_review():
    phrasings = [{"template": "infobox person", "field": "birthplace", "phrasing": "{root} was born in {value}.",
                  "format_ok": "True", "format_issue": "", "reviewed": "False"},
                 {"template": "infobox album", "field": "label", "phrasing": "{root} was released by {value}.",
                  "format_ok": "True", "format_issue": "", "reviewed": "False"}]
    sheet = [{"template": "infobox person", "field": "birthplace", "decision": "ok", "corrected_phrasing": ""},
             {"template": "infobox album", "field": "label", "decision": "fix",
              "corrected_phrasing": "{root} was released on the label {value}."}]
    rows, problems, keys = apply_phrasing_review(phrasings, sheet)
    assert problems == [] and len(keys) == 2
    assert rows[1]["phrasing"] == "{root} was released on the label {value}." and rows[1]["reviewed"] is True
    _, problems, _ = apply_phrasing_review(phrasings, [{"template": "infobox album", "field": "label",
                                                        "decision": "fix", "corrected_phrasing": "{value} label."}])
    assert problems and "fails the format check" in problems[0]
