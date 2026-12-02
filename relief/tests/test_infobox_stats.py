from collections import Counter
from pathlib import Path

from relief.infobox_stats import count_page, lead_wikitext, normalize_field, page_field_links, wilson_lower

FIXTURES = Path(__file__).parent / "fixtures"


def test_lead_wikitext_stops_at_first_heading():
    text = "{{Infobox person\n| name = X\n}}\nX is a singer.\n\n== Early life ==\nBorn ...\n=== Sub ===\n"
    assert lead_wikitext(text) == "{{Infobox person\n| name = X\n}}\nX is a singer.\n\n"
    assert lead_wikitext("no headings") == "no headings"


def test_normalize_field_merges_spelling_variants():
    assert normalize_field("birth_place") == normalize_field("birthplace") == "birthplace"
    assert normalize_field("notable_works") == normalize_field("notableworks")
    assert normalize_field("spouse2") == "spouse"


def test_wilson_lower_bound():
    assert wilson_lower(0, 0) == 0.0
    assert abs(wilson_lower(95, 100) - 0.888) < 0.002
    assert wilson_lower(200, 200) > 0.98


def test_count_page_counts_pages_once_and_links_each_time():
    fields = [("infobox person", "birthplace", "birth_place", ["Tupelo,_Mississippi", "Mississippi"]),
              ("infobox person", "spouse", "spouse", ["Priscilla_Presley", "Unknown_title"])]
    title_qid = {"Tupelo,_Mississippi": "Q1", "Mississippi": "Q2", "Priscilla_Presley": "Q3"}
    edges = {("R", "Q1"): [("P19", "out")], ("R", "Q3"): [("P26", "out"), ("P26", "in")]}
    counts = Counter()
    count_page("R", fields, title_qid, edges, counts)
    assert counts[("field", "infobox person", "birthplace")] == 1
    assert counts[("linked", "infobox person", "birthplace")] == 1
    assert counts[("links", "infobox person", "spouse")] == 2
    assert counts[("resolved", "infobox person", "spouse")] == 1
    assert counts[("match_pages", "infobox person", "birthplace", "P19", "out")] == 1
    assert counts[("match_pages", "infobox person", "spouse", "P26", "in")] == 1
    assert counts[("raw", "infobox person", "birthplace", "birth_place")] == 1


def test_page_field_links_reads_the_elvis_infobox():
    fields = page_field_links((FIXTURES / "Elvis_Presley.lead.wiki").read_text(encoding="utf-8"))
    by_field = {(f, raw): targets for _, f, raw, targets in fields}
    assert any(t.startswith("Tupelo") for t in by_field[("birthplace", "birth_place")])
    assert all(template.startswith("infobox") for template, *_ in fields)
