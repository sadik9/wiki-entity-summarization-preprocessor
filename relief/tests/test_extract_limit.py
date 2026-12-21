import json

from relief import align


class FakeBase:
    edges = {"Q1": 5, "Q30": 2_676_156}

    def anchors_available(self):
        return None

    def edge_count(self, qid):
        return self.edges[qid]

    def labels(self, qids):
        return {q: ("United States", None) for q in qids}


def test_roots_above_the_edge_limit_are_skipped_and_listed(tmp_path, monkeypatch):
    extracted = []

    def fake_extract(kb, qid, use_anchors):
        extracted.append(qid)
        return [], {"root": qid, "label": "x"}

    monkeypatch.setattr(align, "extract_root", fake_extract)
    manifest = align.run_extract(FakeBase(), ["Q1", "Q30"], tmp_path / "a", "abc")
    assert extracted == ["Q1"] and manifest["max_edges"] == 1_000_000
    assert manifest["skipped"] == [{"root": "Q30", "label": "United States", "edges": 2_676_156}]
    reports = [json.loads(line) for line in open(tmp_path / "a" / "roots.jsonl", encoding="utf-8")]
    assert reports[0]["edges"] == 5 and reports[1]["skipped"] == "max_edges" and "limit" in reports[1]["error"]
    align.run_extract(FakeBase(), ["Q1", "Q30"], tmp_path / "b", "abc", max_edges=None)          # no limit
    assert extracted == ["Q1", "Q1", "Q30"]
