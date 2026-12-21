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


def test_unsure_and_unlabelled_items_do_not_stop_the_report(tmp_path):
    make_gold(tmp_path, b_g3="unsure")
    write(tmp_path / "annotator_A.csv", HEADER, [["G2", "no", "", ""], ["G3", "unsure", "", ""], ["G4", "", "", ""]])
    labels, problems = final_labels(tmp_path)
    assert problems == [] and labels["G3"]["label"] == "unsure" and "G4" not in labels
    result = agreement(tmp_path)
    assert result["items"] == 2 and result["unsure_share"] == 0.5 and not result["passes"]
    write(tmp_path / "adjudication.csv", ["item_id", "final_label", "final_reason", "note"], [["G3", "yes", "", ""]])
    assert final_labels(tmp_path)[0]["G3"] == {"label": "yes", "reason": "", "source": "adjudicated"}


def test_one_annotator_without_overlap(tmp_path):
    make_gold(tmp_path)
    write(tmp_path / "annotator_B.csv", HEADER, [["G5", "no", "wrong_entity", ""]])
    assert agreement(tmp_path) is None


def test_a_typo_is_still_a_problem(tmp_path):
    make_gold(tmp_path)
    write(tmp_path / "calibration.csv", HEADER, [["G1", "yess", "", ""]])
    assert any("yess" in p for p in final_labels(tmp_path)[1])


def test_a_second_agreement_round_uses_fresh_items(tmp_path):
    from relief.gold import agreement_rounds, extend_overlap

    header = ["item_id", "evidence", "label", "reason", "note"]
    items = [f"G{n}" for n in range(1, 7)]
    write(tmp_path / "key.csv", ["item_id", "set", "stratum"], [[i, "overlap" if i in ("G1", "G2") else "single", "s"] for i in items])
    write(tmp_path / "annotator_A.csv", header, [["G1", "e1", "yes", "", ""], ["G2", "e2", "no", "not_stated", ""],
                                                 ["G3", "e3", "yes", "", ""], ["G5", "e5", "", "", ""]])
    write(tmp_path / "annotator_B.csv", header, [["G1", "e1", "no", "not_stated", ""], ["G2", "e2", "unsure", "", ""],
                                                 ["G4", "e4", "", "", ""], ["G6", "e6", "", "", ""]])
    assert not agreement_rounds(tmp_path)["overlap"]["passes"]
    assert extend_overlap(tmp_path, 2) == {"round": "overlap_2", "items": 2, "first": "G4", "last": "G5"}   # G3 is labelled
    for name in ("annotator_A", "annotator_B"):
        with open(tmp_path / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
            rows = {r["item_id"]: r for r in csv.DictReader(f)}
        assert rows["G4"]["evidence"] == "e4" and rows["G1"]["label"]                        # earlier labels stay
        write(tmp_path / f"{name}.csv", header, [[i, r["evidence"], r["label"] or ("yes" if i == "G4" else "no"),
                                                  r["reason"] or ("" if r["label"] or i == "G4" else "not_stated"), ""]
                                                 for i, r in rows.items() if i != "G6"])
    rounds = agreement_rounds(tmp_path)
    assert rounds["overlap"]["items"] == 2 and rounds["overlap_2"]["kappa"] == 1.0 and rounds["overlap_2"]["passes"]


def test_sheets_with_labels_are_not_overwritten(tmp_path):
    import pytest

    from relief.gold import write_sheets

    (tmp_path / "gold").mkdir()
    write(tmp_path / "gold" / "calibration.csv", HEADER, [["G1", "yes", "", ""]])
    with pytest.raises(FileExistsError):
        write_sheets(tmp_path, [], {}, {}, {})
