import csv
import importlib.util
from pathlib import Path

import pytest

from relief.csvio import read_csv
from relief.gold import _text, agreement, write_sheets

SCRIPT = Path(__file__).parent.parent / "scripts" / "check_gold_sheet.py"


def test_descriptions_are_cleaned():
    assert _text('"inverse property of ""part of"" (P361)"') == 'inverse property of "part of" (P361)'
    assert _text('"quoted" and "quoted"') == '"quoted" and "quoted"'
    assert _text("1919\u00e2\u0080\u00931933") == "1919\u20131933"
    assert _text("caf\u00e9") == "caf\u00e9" and _text(None) == ""


def test_sheets_show_what_kind_of_entity_is_meant(tmp_path):
    instance = {"root": "Q869", "subject": "Q131217", "predicate": "P17", "object": "Q869", "unit": "s1",
                "evidence_type": "prose", "evidence": "x", "context": "", "mention": "x", "mention_source": "label",
                "mention_rule": "unique", "multi_predicate": False, "naming": False, "in_original_gt": False}
    write_sheets(tmp_path, [instance], {"Q869": "Thailand", "Q131217": "Thailand"}, {"P17": ("country", "state")},
                 {"Q869": 1}, {"Q869": "country in Southeast Asia", "Q131217": "kingdom from 1782"}, n=0, calibration=1)
    row = read_csv(tmp_path / "gold" / "calibration.csv")[0]
    assert row["subject_description"] == "kingdom from 1782" and row["object_description"] == "country in Southeast Asia"


def test_a_file_that_is_not_utf8_is_named(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes("item_id,note\nG1,Buñuel\n".encode("cp1252"))
    with pytest.raises(ValueError, match="CSV UTF-8"):
        read_csv(path)


def test_agreement_refuses_labels_that_do_not_exist(tmp_path):
    for name, label in (("annotator_A", "yes"), ("annotator_B", "ja")):
        with open(tmp_path / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([["item_id", "label", "reason"], ["G1", label, ""]])
    with pytest.raises(ValueError, match="G1 'ja'"):
        agreement(tmp_path)


def test_a_wrong_label_stops_the_report_before_anything_is_written(tmp_path):
    from relief.gold import report

    def sheet(name, *rows):
        with open(tmp_path / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
    sheet("key", ["item_id", "set", "stratum", "in_original_gt"], ["G1", "overlap", "prose/link", "True"])
    sheet("calibration", ["item_id", "label", "reason"])
    sheet("annotator_A", ["item_id", "label", "reason"], ["G1", "ja", ""])
    sheet("annotator_B", ["item_id", "label", "reason"], ["G1", "no", "not_stated"])
    sheet("adjudication", ["item_id", "final_label", "final_reason", "note"], ["G1", "yes", "", ""])
    with pytest.raises(ValueError, match="G1 'ja'"):
        report(tmp_path, [])
    assert not (tmp_path / "gold_labels.csv").exists()


@pytest.mark.skipif(not SCRIPT.exists(), reason="the Docker image has no scripts/")
def test_check_of_filled_sheets():
    spec = importlib.util.spec_from_file_location("check_gold_sheet", SCRIPT)
    check_gold_sheet = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check_gold_sheet)
    empty = {"subject_label": "s", "predicate_label": "p", "object_label": "o", "mention": "April 1917", "label": "", "reason": "", "note": ""}
    original = [{"item_id": f"G{i}", **empty} for i in range(1, 7)]
    answers = [("yes", "", ""), ("no", "", ""), ("yes", "not_stated", ""), ("unsure", "", ""), ("", "", "")]
    filled = [{**r, "label": l, "reason": x, "note": n} for r, (l, x, n) in zip(original, answers)]
    filled[0]["mention"] = "Apr-17"
    problems, changed, unlabelled = check_gold_sheet.check(original, filled)
    assert [p.split(":")[0] for p in problems] == ["G2", "G3", "G4", "G6"] and unlabelled == 1
    assert changed == ["G1: mention 'April 1917' -> 'Apr-17'"]
    other = [{**filled[0], "label": "no", "reason": "not_stated"}, filled[4]]
    assert [d[0] for d in check_gold_sheet.differences(filled, other)] == ["G1"]
