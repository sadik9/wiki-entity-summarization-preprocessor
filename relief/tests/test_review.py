import csv
import json

import pytest

from relief.review import _read_csv, apply_review, apply_template_review, merge_removed, removed_rows


def _sheet_row(pid, direction, usable, decision, corrected, note=""):
    return {"property_id": pid, "label": "x", "description": "d", "direction": direction, "examples": "a -> b",
            "usable_templates": usable, "decision": decision, "corrected_templates": corrected, "note": note}


def test_removed_rows_and_merge_back():
    sheet = [_sheet_row("P735", "forward", "{subject}'s given name is {object}. | {subject} has the first name {object}.",
                        "fix", "{subject}'s given name is {object}. | {subject} has the given name {object}."),
             _sheet_row("P21", "forward", "{subject} is {object}. | {subject} identifies as {object}.", "generic", ""),
             _sheet_row("P19", "forward", "{subject} was born in {object}.", "ok", "")]
    removed = removed_rows(sheet)
    assert [(r["property_id"], r["removed_template"]) for r in removed] == [
        ("P735", "{subject} has the first name {object}."), ("P21", "{subject} is {object}."),
        ("P21", "{subject} identifies as {object}.")]
    assert removed[1]["templates_now"] == "(generic sentence only)"
    decided = [{**removed[0], "decision": "keep"}, {**removed[1], "decision": "Keep"}, {**removed[2], "decision": "drop"}]
    rows, problems, restored = merge_removed(sheet, decided)
    assert problems == [] and restored == 2
    assert rows[0]["corrected_templates"].endswith("| {subject} has the first name {object}.")
    assert rows[1]["decision"] == "fix" and rows[1]["corrected_templates"] == "{subject} is {object}."
    assert rows[2] == sheet[2]
    _, problems, _ = merge_removed(sheet, [{**removed[0], "decision": ""}])
    assert problems and "keep or drop" in problems[0]


def test_sheet_saved_by_excel_with_semicolons_and_bom(tmp_path):
    for delimiter in (",", ";"):
        path = tmp_path / f"sheet{delimiter == ';'}.csv"
        path.write_text(f"property_id{delimiter}direction{delimiter}decision{delimiter}corrected_templates\n"
                        f"P54{delimiter}forward{delimiter}fix{delimiter}{{subject}} played for {{object}}.\n",
                        encoding="utf-8-sig")
        assert _read_csv(path) == [{"property_id": "P54", "direction": "forward", "decision": "fix",
                                    "corrected_templates": "{subject} played for {object}."}]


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


def test_ok_keeps_templates_written_in_an_earlier_review():
    first, _, _ = apply_template_review(BANK, [{"property_id": "P800", "direction": "forward", "decision": "fix",
                                                "corrected_templates": "{subject} is famous for {object}."}])
    rows, _, _ = apply_template_review(first, [{"property_id": "P800", "direction": "forward", "decision": "ok",
                                                "corrected_templates": ""}])
    assert [r["template"] for r in rows if r["source"] == "reviewed"] == ["{subject} is famous for {object}."]


def test_top_up_in_a_new_version_counts_earlier_reviews(tmp_path):
    from relief.review import new_version
    from relief.template_checks import CHECK_COLUMNS
    from relief.templates import BANK_COLUMNS

    old = tmp_path / "v1"
    old.mkdir()
    with open(old / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=BANK_COLUMNS + CHECK_COLUMNS, delimiter="\t", restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows([{**r, "reviewed": "True"} if r["property_id"] == "P19" else r for r in BANK])
    (old / "manifest.json").write_text(json.dumps({"model": "m", "review": {"reviewed_directions": 1}}))
    before = (old / "bank.tsv").read_bytes()
    new_version(old, tmp_path / "v2")
    (tmp_path / "v2" / "review_sheet.csv").write_text(
        "property_id,direction,decision,corrected_templates\nP54,forward,ok,\n", encoding="utf-8")
    usage = [{"predicate": p, "root_is_subject": True} for p in ["P19"] * 6 + ["P54"] * 3 + ["P800"]]
    result = apply_review(tmp_path / "v2", usage)
    assert result == {"written": True, "reviewed_directions": 2, "in_this_sheet": 1, "reviewed_coverage": 0.9}
    manifest = json.loads((tmp_path / "v2" / "manifest.json").read_text())
    assert manifest["based_on"]["bank"] == "v1" and manifest["based_on"]["review"] == {"reviewed_directions": 1}
    assert (old / "bank.tsv").read_bytes() == before
    with pytest.raises(FileExistsError):
        new_version(old, tmp_path / "v2")


def test_going_back_from_fix_to_ok_restores_the_templates_the_sheet_showed():
    row = {"property_id": "P800", "direction": "forward", "corrected_templates": "",
           "usable_templates": "{subject} is known for the notable work {object}. | {subject} created the notable work {object}."}
    fixed, _, _ = apply_template_review(BANK, [{**row, "decision": "fix", "corrected_templates": "{subject} is famous for {object}."}])
    rows, _, _ = apply_template_review(fixed, [{**row, "decision": "ok"}])
    mine = [r for r in rows if r["property_id"] == "P800" and r["source"] != "generic"]
    assert [r["source"] for r in mine] == ["generated", "generated"] and all(str(r["usable"]) == "True" for r in mine)


def test_a_sheet_from_another_folder_can_be_imported(tmp_path):
    from relief.templates import BANK_COLUMNS

    with open(tmp_path / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=BANK_COLUMNS + ["usable"], delimiter="\t", extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(BANK)
    sheet = tmp_path / "from_excel.csv"
    sheet.write_text("property_id;direction;decision;corrected_templates\nP54;forward;ok;\n", encoding="utf-8-sig")
    result = apply_review(tmp_path, [{"predicate": "P54", "root_is_subject": True}], sheet)
    assert result["written"] and result["reviewed_coverage"] == 1.0


def test_ok_does_not_switch_the_generated_copy_of_a_reviewed_sentence_on_again():
    bank = [{"property_id": "P463", "direction": "forward", "rank": 1, "template": t, "source": source, "usable": source == "reviewed", "reviewed": True}
            for t, source in (("{subject} is a member of {object}.", "generated"), ("{subject} is a member of {object}.", "reviewed"))]
    rows, problems, _ = apply_template_review(bank, [_sheet_row("P463", "forward", "{subject} is a member of {object}.", "ok", "")])
    assert problems == [] and [(r["source"], r["usable"]) for r in rows] == [("generated", False), ("reviewed", True)]
