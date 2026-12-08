import csv

from relief.gold import agreement, final_labels, weighted_rate

HEADER = ["item_id", "label", "reason", "note"]


def write(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def make_gold(tmp_path, b_g3="no"):
    write(tmp_path / "key.csv", ["item_id", "set", "stratum", "in_original_gt"],
          [["G1", "calibration", "s", "True"], ["G2", "overlap", "s", "True"], ["G3", "overlap", "s", "False"],
           ["G4", "single", "s", "False"], ["G5", "single", "s", "True"]])
    write(tmp_path / "calibration.csv", HEADER, [["G1", "yes", "", ""]])
    write(tmp_path / "annotator_A.csv", HEADER, [["G2", "no", "", ""], ["G3", "yes", "", ""], ["G4", "yes", "", ""]])
    write(tmp_path / "annotator_B.csv", HEADER,
          [["G2", "no", "wrong_relation", ""], ["G3", b_g3, "not_stated" if b_g3 == "no" else "", ""],
           ["G5", "no", "wrong_entity", ""]])


def test_final_labels_need_adjudication_of_disagreements(tmp_path):
    make_gold(tmp_path)
    _, problems = final_labels(tmp_path)
    assert any("G3" in p and "disagree" in p for p in problems)
    # G2: A said no without a reason -> problem reported only if neither annotator gave one; B did, so B's is used
    write(tmp_path / "adjudication.csv", ["item_id", "final_label", "final_reason", "note"], [["G3", "yes", "", ""]])
    labels, problems = final_labels(tmp_path)
    assert problems == []
    assert labels["G1"]["source"] == "calibration"
    assert labels["G2"] == {"label": "no", "reason": "wrong_relation", "source": "agreed"}
    assert labels["G3"] == {"label": "yes", "reason": "", "source": "adjudicated"}
    assert labels["G4"]["source"] == "A" and labels["G5"]["source"] == "B"


def test_agreement_uses_the_independent_labels(tmp_path):
    make_gold(tmp_path)
    result = agreement(tmp_path)
    assert result["items"] == 2 and result["disagreements"] == 1 and result["agreement"] == 0.5


def test_weighted_rate_counts_each_item_for_its_stratum():
    # stratum a: 1 sampled of 9 in the run (weight 9), stratum b: 1 of 1 (weight 1)
    rows = [{"stratum": "a", "label": "yes"}, {"stratum": "b", "label": "no"}]
    assert weighted_rate(rows, {"a": 9, "b": 1}, lambda r: True, lambda r: r["label"] == "yes") == 0.9
