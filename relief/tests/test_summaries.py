import pytest

from relief import relations
from relief.summaries import collapse, decide_evidence, edges, template_ids

REL = relations.from_rows([("P40", "inverse", "P8810"), ("P22", "subproperty_of", "P8810"), ("P26", "symmetric", ""),
                           ("P3373", "subproperty_of", "P1038"), ("P1038", "symmetric", "")], "test")


def inst(s, p, o, unit="s1", root="Q1"):
    return {"root": root, "subject": s, "predicate": p, "object": o, "unit": unit, "root_is_subject": s == root,
            "evidence_type": "prose", "evidence": "x", "mention": "m", "mention_source": "link",
            "mention_rule": "link", "naming": False}


def pair(i, template, p_entail, sets=("reviewed",)):
    return {**{k: i[k] for k in ("root", "subject", "predicate", "object", "unit")}, "template": template,
            "sets": list(sets), "p_entail": p_entail, "p_neutral": 0.0, "p_contra": 1 - p_entail}


def edge(s, p, o, score, root="Q1"):
    return {"root": root, "subject": s, "predicate": p, "object": o, "score": score, "collapsed_from": "",
            "best_per_pair": False}


def test_relations_inverse_is_mutual_and_symmetric_needs_same_property():
    assert REL.same_fact("P22", "P40") and REL.same_fact("P40", "P22")
    assert REL.same_fact("P26", "P26") and not REL.same_fact("P26", "P451")
    assert not REL.same_fact("P22", "P22")
    assert REL.same_fact("P8810", "P40") and not REL.same_fact("P22", "P8810")  # father ⊂ parent; parent inverse child
    assert not REL.same_fact("P3373", "P1038")                                  # symmetry is not inherited
    deep = relations.from_rows([("P361", "inverse", "P527"), ("P9001", "subproperty_of", "P9002"),
                                ("P9002", "subproperty_of", "P361")], "test")
    assert deep.same_fact("P9002", "P527") and not deep.same_fact("P9001", "P527")       # one level of subproperty only


def test_evidence_score_is_the_mean_over_the_set_and_tau_decides():
    a, b = inst("Q1", "P19", "Q5"), inst("Q1", "P19", "Q5", unit="ib:infobox person|birth_place")
    pairs = [pair(a, "t1", 0.9), pair(a, "t2", 0.5), pair(a, "g", 0.1, sets=("generated",)),
             pair(b, "t1", 0.7), pair(b, "t2", 0.6)]
    ids = {("P19", "forward", "t1"): "P19:forward:r1", ("P19", "forward", "t2"): "P19:forward:r2"}
    evidence = decide_evidence([a, b, a], pairs, ids, "reviewed", "mean", 0.63)
    assert [(round(e["score"], 3), e["accepted"], e["template_id"]) for e in evidence] == [
        (0.7, True, "P19:forward:r1"), (0.65, True, "P19:forward:r1")]           # the duplicate instance counts once
    best = edges(evidence)
    assert len(best) == 1 and round(best[0]["score"], 3) == 0.7 and best[0]["unit"] == "s1"


def test_collapse_keeps_the_root_as_subject_copy():
    kept = collapse([edge("Q1", "P40", "Q2", 0.9), edge("Q2", "P22", "Q1", 0.95),   # child / father: one fact
                     edge("Q1", "P26", "Q3", 0.8), edge("Q3", "P26", "Q1", 0.7),    # spouse both ways
                     edge("Q4", "P737", "Q1", 0.9), edge("Q1", "P737", "Q4", 0.9)], REL)  # not declared: both stay
    facts = [(e["subject"], e["predicate"], e["object"], e["collapsed_from"]) for e in kept]
    assert ("Q1", "P40", "Q2", "Q2|P22|Q1") in facts and ("Q1", "P26", "Q3", "Q3|P26|Q1") in facts
    assert len(kept) == 4 and ("Q4", "P737", "Q1", "") in facts


def test_best_per_pair_marks_one_edge_per_neighbour():
    kept = collapse([edge("Q1", "P551", "Q2", 0.8), edge("Q1", "P20", "Q2", 0.9), edge("Q1", "P119", "Q2", 0.9),
                     edge("Q1", "P19", "Q3", 0.5)], REL)
    best = {(e["predicate"], e["object"]) for e in kept if e["best_per_pair"]}
    assert best == {("P20", "Q2"), ("P19", "Q3")}                    # tie 0.9: the lower property id wins


def test_template_ids_prefer_reviewed_and_cover_generic_in_both_directions():
    rows = [{"property_id": "P19", "direction": "forward", "template": "t", "template_id": "P19:forward:1",
             "source": "generated"},
            {"property_id": "P19", "direction": "forward", "template": "t", "template_id": "P19:forward:r1",
             "source": "reviewed"},
            {"property_id": "P19", "direction": "forward", "template": "g", "template_id": "P19:generic",
             "source": "generic"}]
    ids = template_ids(rows)
    assert ids[("P19", "forward", "t")] == "P19:forward:r1" and ids[("P19", "inverse", "g")] == "P19:generic"


class FakeCursor:
    def __init__(self, rows):
        self.rows, self.result = rows, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, *a):
        self.result = [(self.rows is not None,)] if "to_regclass" in sql else (self.rows or [])

    def fetchone(self):
        return self.result[0]

    def fetchall(self):
        return self.result


class FakePg:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self):
        return FakeCursor(self.rows)


@pytest.mark.parametrize("dump, bundled, expected", [
    ([("P22", "inverse", "P40")], True, "dump table"),
    ([], True, "(bundled)"),                                              # an empty table does not count
    (None, False, "(fetched now)"),
])
def test_source_order_dump_then_snapshot_then_fetch(tmp_path, monkeypatch, dump, bundled, expected):
    snapshot = tmp_path / "wikidata-property-relations-2026-12-09.tsv"
    relations.write_snapshot([("P26", "symmetric", "")], snapshot, "2026-12-09")
    monkeypatch.setattr(relations, "bundled_snapshots", lambda: [snapshot] if bundled else [])
    loaded = relations.load(FakePg(dump), tmp_path / "runs", fetcher=lambda ids: [("P3373", "symmetric", "")])
    assert expected in loaded.source
    if expected == "(fetched now)":
        assert loaded.symmetric == {"P3373"}
        again = relations.load(FakePg(None), tmp_path / "runs", fetcher=lambda ids: pytest.fail("fetched twice"))
        assert "fetched now" not in again.source                          # the saved snapshot is reused


def test_entity_rows_read_the_property_page_json():
    def st(value, rank="normal"):
        return {"rank": rank, "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": value}}}}
    entity = {"id": "P22", "claims": {"P1696": [st("P40"), st("P8810", rank="deprecated")],
                                      "P2302": [st("Q21503250"), st("Q21510862")]}}
    entity["claims"]["P1647"] = [st("P8810")]
    assert relations.entity_rows(entity) == [("P22", "inverse", "P40"), ("P22", "subproperty_of", "P8810"),
                                             ("P22", "symmetric", "")]
    assert relations.entity_rows({"id": "P19", "claims": {"P2302": [st("Q21510862", rank="deprecated")]}}) == []


def test_stats_counts_collapsed_twins_as_covered_and_reports_per_set():
    from relief.stats import aggregate, per_root
    instances = [{"root": "Q1", "subject": "Q2", "predicate": "P22", "object": "Q1", "in_original_gt": True},
                 {"root": "Q1", "subject": "Q1", "predicate": "P19", "object": "Q5", "in_original_gt": True}]
    reports = [{"root": "Q1", "label": "A", "original_gt_without_evidence": [["Q1", "P27", "Q6"]]},
               {"root": "Q9", "error": "no English Wikipedia article in the database"}]
    summaries = [{"root": "Q1", "subject": "Q1", "predicate": "P40", "object": "Q2", "collapsed_from": "Q2|P22|Q1",
                  "best_per_pair": "True"},
                 {"root": "Q1", "subject": "Q1", "predicate": "P106", "object": "Q7", "collapsed_from": "",
                  "best_per_pair": "True"}]
    rows = per_root(instances, reports, summaries, {"Q1": ["WikiPro"], "Q9": ["WikiPro", "WikiCinema"]})
    q1 = rows[0]
    assert (q1["relief"], q1["original"], q1["original_with_evidence"], q1["original_in_relief"]) == (2, 3, 2, 1)
    agg = aggregate(rows)
    assert agg["roots"] == 2 and agg["roots_without_article"] == 1 and agg["original_in_relief"] == round(1 / 3, 4)
    assert dict(agg["top_predicates_only_original"]) == {"P19": 1, "P27": 1}


def test_reviewed_coverage_lists_the_most_used_unreviewed_rows():
    from relief.review import reviewed_coverage
    bank = [{"property_id": "P19", "direction": "forward", "source": "generated", "reviewed": "True"},
            {"property_id": "P20", "direction": "forward", "source": "generic", "reviewed": "True"}]
    inst = [{"predicate": "P19", "root_is_subject": True}] * 3 + [{"predicate": "P20", "root_is_subject": True}]
    result = reviewed_coverage(bank, inst)
    assert result["reviewed_coverage"] == 0.75 and result["unreviewed_top"][0]["property_id"] == "P20"


def test_a_variant_never_touches_the_ground_truth_of_the_run(tmp_path):
    import json

    from relief.summaries import summarise

    run, bank = tmp_path / "run", tmp_path / "b1"
    (run / "scores" / "roberta_b1").mkdir(parents=True)
    bank.mkdir()
    (bank / "bank.tsv").write_text("template_id\tproperty_id\tdirection\ttemplate\tsource\nP19:f:1\tP19\tforward\tt1\tgenerated\n")
    i = inst("Q1", "P19", "Q5")
    (run / "instances.jsonl").write_text(json.dumps(i) + "\n")
    (run / "scores/roberta_b1/pairs.jsonl").write_text(json.dumps(pair(i, "t1", 0.7)) + "\n")
    (run / "scores/roberta_b1/manifest.json").write_text(json.dumps({"dtype": "float32"}))
    summarise(None, run, bank, REL, "c", tau=0.63, write_db=False)
    before = (run / "summaries" / "summaries.tsv").read_bytes()
    result = summarise(None, run, bank, REL, "c", tau=0.9, variant="C")          # pg is None: no database access
    assert result["summaries"] == 0 and (run / "summaries" / "C" / "summaries.tsv").exists()
    assert (run / "summaries" / "summaries.tsv").read_bytes() == before


def test_level_5_by_topic_and_infobox(tmp_path):
    import json

    from relief.stats import seed_set_stats

    (tmp_path / "summaries").mkdir()
    (tmp_path / "instances.jsonl").write_text("")
    (tmp_path / "roots.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (
        {"root": "Q1", "infobox_fields": 4}, {"root": "Q2", "infobox_fields": 0}, {"root": "Q3", "skipped": "max_edges"})))
    (tmp_path / "summaries" / "summaries.tsv").write_text("root\tsubject\tpredicate\tobject\tcollapsed_from\tbest_per_pair\n" + "".join(
        f"Q1\tQ1\tP1\tQ{n}\t\tTrue\n" for n in range(10, 20)))
    seeds = tmp_path / "seeds.csv"
    seeds.write_text("qid,name,seed_sets,categories\nQ1,A,V,History\nQ2,B,V,Arts\n")
    result = seed_set_stats(tmp_path, seeds)
    assert result["level_5_by_topic"]["History"] == {"roots": 1, "enough_summaries": 1, "share": 1.0}
    assert result["level_5_by_infobox"]["no"]["enough_summaries"] == 0
    seeds.write_text("qid,name,seed_sets,categories\nQ9,A,V,History\n")
    with pytest.raises(ValueError, match="--seeds"):
        seed_set_stats(tmp_path, seeds)
