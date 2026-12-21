from relief.anchors import page_anchor_counts
from relief.policy import exclusion_reason
from relief.seeds import allocate, select_pilot, usage_roots


def test_usage_roots_dedups_seeds_and_skips_internal_random_pages():
    seed_sets = {"WikiLitArt": [{"qid": "Q1", "name": "A", "category": "writer"},
                                {"qid": "Q2", "name": "B", "category": "poet"}],
                 "WikiPro": [{"qid": "Q2", "name": "B", "category": "poet"}]}          # Q2 in two sets: kept once
    articles = ["Q1", "Q2", "Q10", "Q11", "Q12", "Q13"]
    classes = {"Q10": {"Q4167410"}, "Q11": {"Q5"}, "Q12": {"Q5"}, "Q13": {"Q5"}}     # Q10: disambiguation page

    def run():
        return usage_roots(seed_sets, articles, lambda qids: {q: classes.get(q, set()) for q in qids}, n_random=2,
                           rng_seed=7, excluded_classes=frozenset({"Q4167410"}))
    rows = run()
    assert [r["qid"] for r in rows[:2]] == ["Q1", "Q2"]
    random_qids = [r["qid"] for r in rows if r["seed_set"] == "random"]
    assert len(random_qids) == 2 and not {"Q1", "Q2", "Q10"} & set(random_qids)
    assert rows == run()


def test_anchor_counts_keep_the_visible_text():
    counts = page_anchor_counts(
        "[[Tupelo, Mississippi|''Tupelo'']] and [[guitar]]s, [[Graceland]] and [[Graceland]], "
        "[[File:x.jpg|thumb|caption]], [[wikt:legend|legend]], [[Elvis Presley#Career|his career]]")
    assert counts == {("Tupelo,_Mississippi", "Tupelo"): 1, ("Guitar", "guitar"): 1, ("Graceland", "Graceland"): 2,
                      ("Elvis_Presley", "his career"): 1}


def test_allocation_gives_every_category_a_seed_and_respects_the_total():
    share = allocate({"actor": 411, "film": 89}, 12)
    assert sum(share.values()) == 12 and share["film"] >= 1 and share["actor"] > share["film"]
    assert sum(allocate({c: 10 for c in "abcdefghij"}, 13).values()) == 13


def test_pilot_selection_is_reproducible_and_unique():
    sets = {"A": [{"qid": f"Q{i}", "name": str(i), "category": "x" if i % 2 else "y"} for i in range(40)],
            "B": [{"qid": f"Q{i}", "name": str(i), "category": "z"} for i in range(20, 60)]}
    first = select_pilot(sets, {"A": 6, "B": 6})
    assert first == select_pilot(sets, {"A": 6, "B": 6})
    assert len({r["qid"] for r in first}) == 12


def test_policy_exclusions():
    assert exclusion_reason("Elvis Presley", "P1269", "death of Elvis Presley", set(), False) == "aspect_article"
    assert exclusion_reason("Elvis Presley", "P19", "Tupelo", {"Q515"}, False) is None
    assert exclusion_reason("Elvis Presley", "P921", "x", {"Q1371849"}, False) == "list_like"
    assert exclusion_reason("Elvis Presley", "P971", "Category:x", {"Q4167836"}, False) == "wikimedia_internal"
    assert exclusion_reason("Elvis Presley", "P26", "Q303", set(), True) == "self_loop"


def test_sub_articles_about_a_region_are_excluded_through_any_property():
    aspects = {"Q74817647", "Q1"}
    def reason(root, neighbour, classes, title=""):
        return exclusion_reason(root, "P17", neighbour, classes, False, set(), aspects, title)
    assert reason("Australia", "Islam in Australia", {"Q1"}) == "regional_aspect"
    assert reason("People's Republic of China", "time in China", {"Q1"}, "China") == "regional_aspect"
    assert reason("Italy", "Italian cuisine", {"Q1"}, "Italy") is None              # the name isn't in it
    assert reason("Singapore", "Parliament of Singapore", {"Q35749"}, "Singapore") is None      # a real entity
    assert reason("", "Islam in Australia", {"Q1"}) is None                          # a root without a name


def test_subclasses_are_followed_to_any_depth_and_read_once():
    from relief.candidates import KnowledgeBase
    below = {"A": ["B", "C"], "B": ["D"], "D": ["A"]}                                # a cycle, as in Wikidata
    calls = []

    class Session:
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def run(self, _query, ids):
            calls.append(ids)
            return [{"c": c} for i in ids for c in below.get(i, [])]

    kb = KnowledgeBase(None, type("Driver", (), {"session": lambda self, database: Session()})())
    assert kb.subclasses("A") == {"A", "B", "C", "D"}
    n = len(calls)
    assert kb.subclasses("A") == {"A", "B", "C", "D"} and len(calls) == n


def test_repair_title_undoes_utf8_read_as_latin1_and_leaves_good_titles_alone():
    from relief.anchors import repair_title
    assert repair_title("AssociaÃ§Ã£o_Desportiva_SÃ£o_Caetano") == "Associação_Desportiva_São_Caetano"
    assert repair_title("Danuta_WaÅ\x82Ä\x99sa") == "Danuta_Wałęsa"
    assert repair_title("AD_São_Caetano") == "AD_São_Caetano"
    assert repair_title("Elvis_Presley") == "Elvis_Presley"


def test_gold_allocation_keeps_rare_strata_and_the_total():
    from relief.gold import allocate
    share = allocate({"big": 2000, "mid": 500, "rare": 12}, 1000, 30)
    assert share["rare"] == 12 and sum(share.values()) == 1000 and share["big"] > share["mid"] >= 30


def test_label_prefix_classes_count_as_wikimedia_internal():
    assert exclusion_reason("X", "P1", "y", {"Q104635718"}, False, internal_classes={"Q104635718"}) == "wikimedia_internal"
    assert exclusion_reason("X", "P1", "y", {"Q12139612"}, False) == "list_like"
