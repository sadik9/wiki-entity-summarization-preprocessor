from relief.properties import Reservoir, clean_text, load_resource, relation_shares


def test_clean_text_repairs_garbling_and_csv_quoting():
    assert clean_text("e.g. â\u0080\u009cHeideggerâ\u0080\u009d") == "e.g. “Heidegger”"
    assert clean_text('"actor [use ""character role"" (P453)]"') == 'actor [use "character role" (P453)]'
    assert clean_text("Monuments de mÃ©moire ID") == "Monuments de mémoire ID"
    assert clean_text("place of birth") == "place of birth"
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
