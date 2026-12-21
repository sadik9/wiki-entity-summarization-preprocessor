import json

import pytest

from relief import relations
from relief.seed_check import check, new_fields, possible_facts, write_run

REL = relations.from_rows([("P40", "inverse", "P22"), ("P47", "symmetric", "")], "test")


def inst(root, s, p, o, unit="s1", kind="prose"):
    return {"root": root, "subject": s, "predicate": p, "object": o, "neighbour": o if s == root else s, "unit": unit,
            "root_is_subject": s == root, "evidence_type": kind, "evidence": "capital: x"}


def write(run, instances, reports):
    (run / "scores" / "roberta_b1").mkdir(parents=True)
    for name, rows in (("instances.jsonl", instances), ("roots.jsonl", reports),
                       ("scores/roberta_b1/pairs.jsonl", [{"root": i["root"], "p_entail": 0.5} for i in instances])):
        (run / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (run / "manifest.json").write_text(json.dumps({"seeds": len(reports), "policy": "p"}))
    (run / "scores" / "roberta_b1" / "manifest.json").write_text(json.dumps({"bank": "/runs/bank/b1"}))


def test_twins_count_once():
    facts = possible_facts([inst("Q1", "Q1", "P47", "Q2"), inst("Q1", "Q2", "P47", "Q1"),
                            inst("Q1", "Q1", "P47", "Q2", unit="s2"), inst("Q1", "Q1", "P17", "Q2")], REL)
    assert facts["Q1"] == 2                                             # one border, one country


def test_levels_and_the_reduced_run(tmp_path):
    rich = [inst("Q1", "Q1", "P17", f"Q{n}") for n in range(100, 109)] + [
        inst("Q1", "Q1", "P36", "Q200", unit="ib:infobox country|capital", kind="infobox")]
    poor = [inst("Q2", "Q2", "P279", "Q300")]
    run, ref = tmp_path / "run", tmp_path / "ref"
    write(run, rich + poor, [{"root": "Q1", "label": "A", "infobox_fields": 3, "instances": 10,
                              "neighbour_classes": {"Q6256": 9}},
                             {"root": "Q2", "label": "B", "infobox_fields": 0, "instances": 1},
                             {"root": "Q30", "label": "US", "edges": 3_000_000, "skipped": "max_edges", "error": "e"}])
    write(ref, [inst("Q9", "Q9", "P19", "Q8", unit="ib:infobox person|birth_place", kind="infobox")],
          [{"root": "Q9", "neighbour_classes": {"Q5": 1}}])
    bank = [{"property_id": "P17", "direction": "forward", "source": "generated", "reviewed": "True"},
            {"property_id": "P36", "direction": "forward", "source": "generated", "reviewed": "False"},
            {"property_id": "P279", "direction": "forward", "source": "generic", "reviewed": "True"}]
    result, usable = check(run, bank, REL, ref, lambda qids: {"Q6256": "country"})
    assert usable == {"Q1"} and result["extracted"] == 2 and result["skipped_max_edges"][0]["root"] == "Q30"
    assert result["level_1"]["with_infobox"] == [1, 1] and result["level_1"]["without_infobox"] == [0, 1]
    assert result["level_2"]["usable_roots"] == {"instances": 10, "reviewed_coverage": 0.9, "rows_to_review": 1}
    assert result["level_2"]["all_roots"]["rows_to_review"] == 2 and result["properties_missing_in_bank"] == []
    assert result["not_in_reference"]["neighbour_classes"] == [
        {"class": "Q6256", "label": "country", "neighbours": 9, "example_root": "A"}]
    assert (run / "seed_check.json").exists() and (run / "seed_check_roots.csv").exists()

    (tmp_path / "small.partial").mkdir()                                # left over from an interrupted copy
    copy = write_run(run, tmp_path / "small", usable)
    assert not (tmp_path / "small.partial").exists()
    assert copy["lines"] == {"instances.jsonl": 10, "roots.jsonl": 1, "scores/roberta_b1/pairs.jsonl": 10}
    manifest = json.loads((tmp_path / "small" / "manifest.json").read_text())
    assert manifest["derived_from"] == "run" and manifest["instances"] == 10 and manifest["policy"] == "p"
    assert json.loads((tmp_path / "small/scores/roberta_b1/manifest.json").read_text())["bank"] == "/runs/bank/b1"
    with pytest.raises(FileExistsError):
        write_run(run, tmp_path / "small", usable)


def test_new_fields_most_used_first():
    rows = [inst("Q1", "Q1", "P1", "Q2", unit=f"ib:infobox x|{f}", kind="infobox") for f in ["a"] * 2 + ["b"] * 3 + ["c"]]
    assert [f["field"] for f in new_fields(rows, {"c"}, minimum=2)] == ["b", "a"]
