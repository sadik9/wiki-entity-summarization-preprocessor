import random

from relief.properties import Reservoir, clean_text, load_resource, merge_weighted, name_ranges, relation_shares


def test_name_ranges_cover_every_name_exactly_once():
    ranges = name_ranges(digits=3)
    assert len(ranges) == 1000
    for name in ["Q1", "Q5", "Q57", "Q5734", "Q99", "Q100", "Q118000000", "Q999", "L12", "P31", "", "Z"]:
        inside = [(lo, hi) for lo, hi in ranges if (lo is None or name >= lo) and (hi is None or name < hi)]
        assert len(inside) == 1, name


def test_merge_weighted_keeps_k_and_prefers_heavier_items():
    picks = {"heavy": 0, "light": 0}
    for trial in range(300):
        rng, heap = random.Random(trial), []
        merge_weighted(heap, [("heavy", i) for i in range(5)], 100.0, 5, rng)   # stands for 500 edges
        merge_weighted(heap, [("light", i) for i in range(5)], 1.0, 5, rng)     # stands for 5 edges
        assert len(heap) == 5
        for _, (kind, _) in heap:
            picks[kind] += 1
    assert picks["heavy"] > 20 * picks["light"]


def test_clean_text_repairs_garbling_and_csv_quoting():
    assert clean_text("e.g. â\u0080\u009cHeideggerâ\u0080\u009d") == "e.g. “Heidegger”"
    assert clean_text('"actor [use ""character role"" (P453)]"') == 'actor [use "character role" (P453)]'
    assert clean_text("Monuments de mÃ©moire ID") == "Monuments de mémoire ID"
    assert clean_text("place of birth") == "place of birth"
    assert clean_text("cafÃ© Ã ") == "café à"     # "à" garbles to "Ã\xa0": repair before strip
    assert clean_text(None) is None


def test_reservoir_counts_everything_and_caps_samples():
    r = Reservoir(k=3, seed=1)
    for i in range(100):
        r.add("P1", i)
    r.add("P2", "x")
    assert r.counts == {"P1": 100, "P2": 1}
    assert len(r.samples["P1"]) == 3 and set(r.samples["P1"]) <= set(range(100))
    assert r.samples["P2"] == ["x"]


def test_reservoir_is_deterministic():
    def run():
        r = Reservoir(k=5, seed=2026)
        for i in range(1000):
            r.add("P", i)
        return r.samples["P"]
    assert run() == run()


def test_relation_shares_symmetric_and_inverse():
    samples = {
        "P26": [("A", "B"), ("C", "D")],                 # spouse: both stored both ways -> symmetric
        "P22": [("kid1", "dad1"), ("kid2", "dad2"), ("kid3", "dad3"), ("kid4", "dad4")],   # father
    }
    reverse = {
        ("A", "B"): {"P26"}, ("C", "D"): {"P26"},
        ("kid1", "dad1"): {"P40"}, ("kid2", "dad2"): {"P40"}, ("kid3", "dad3"): {"P40"},   # dad -child-> kid
    }
    shares = relation_shares(samples, reverse)
    assert shares["P26"] == (2, 1.0, {})
    assert shares["P22"] == (4, 0.0, {"P40": 0.75})


def test_resource_has_datatype_and_aliases():
    snapshot = load_resource()
    assert snapshot["P26"][0] == "WikibaseItem" and "married to" in snapshot["P26"][1]
    assert snapshot["P12000"][0] == "unknown"           # continuation file: no datatype in the 2023 snapshot
    assert len(snapshot) == 11877
