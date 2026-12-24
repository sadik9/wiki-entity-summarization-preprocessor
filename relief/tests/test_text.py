from pathlib import Path

import pytest

from relief.text import normalize_title, page_links, prepare, render

FIXTURES = Path(__file__).parent / "fixtures"


def lead(name):
    return prepare((FIXTURES / f"{name}.lead.wiki").read_text(encoding="utf-8"))


def field(lead_, param, template=None):
    return next(f for f in lead_.infobox if f.param == param and (template is None or f.template == template))


@pytest.mark.parametrize("raw, expected", [
    ("Tupelo, Mississippi", "Tupelo,_Mississippi"),
    ("rock and roll", "Rock_and_roll"),
    ("Elvis Presley#Early life", "Elvis_Presley"),
    (":Category:Rock music", None),
    ("File:Elvis.jpg", None),
    ("wikt:legend", None),
    ("Star Wars: A New Hope", "Star_Wars:_A_New_Hope"),
])
def test_normalize_title(raw, expected):
    assert normalize_title(raw) == expected


def test_links_keep_exact_offsets():
    text, links = render("He was born in [[Tupelo, Mississippi|Tupelo]] and moved to [[Memphis, Tennessee]].")
    assert text == "He was born in Tupelo and moved to Memphis, Tennessee."
    assert [(text[l.start:l.end], l.target) for l in links] == [
        ("Tupelo", "Tupelo,_Mississippi"), ("Memphis, Tennessee", "Memphis,_Tennessee")]


def test_citations_comments_and_pronunciation_are_dropped():
    text, links = render("'''Bowie''' ({{IPAc-en|ˈ|b|oʊ|i}})<ref>{{cite web|title=x|publisher=[[BBC]]}}</ref> "
                         "was an <!-- note -->English [[singer]].")
    assert text == "Bowie was an English singer."
    assert [l.target for l in links] == ["Singer"]


def test_file_links_and_their_captions_are_dropped():
    text, links = render("[[File:x.jpg|thumb|A [[guitar]] picture]]He played.")
    assert text == "He played." and links == []


def test_elvis_prose():
    elvis = lead("Elvis_Presley")
    assert elvis.sentences[0].text.startswith("Elvis Aaron Presley (January 8, 1935 – August 16, 1977)")
    assert elvis.sentences[0].text.endswith("was an American singer and actor.")
    # every link span points at its anchor text
    for sentence in elvis.sentences:
        for link in sentence.links:
            assert sentence.text[link.start:link.end] == link.anchor


def test_elvis_infobox_fields_items_and_links():
    elvis = lead("Elvis_Presley")
    assert [t for t, _ in field(elvis, "instruments").items] == ["Vocals", "guitar", "piano"]
    assert [l.target for _, ls in field(elvis, "spouse").items for l in ls] == ["Priscilla_Presley"]
    assert field(elvis, "birth_place").items[0][1][0].target == "Tupelo,_Mississippi"
    assert field(elvis, "birth_name").text == "Elvis Aron Presley"
    # the nested military infobox is read, its display-only fields are not
    assert field(elvis, "branch", "infobox military person").items[0][1][0].target == "United_States_Army"
    assert not any(f.param in {"embed_title", "branch_label"} for f in elvis.infobox)


def test_bowie_nested_module_infobox_and_marriage_templates():
    bowie = lead("David_Bowie")
    assert [l.target for _, ls in field(bowie, "spouse").items for l in ls] == ["Angie_Bowie", "Iman_(model)"]
    assert [t for t, _ in field(bowie, "instruments", "infobox musical artist").items][:2] == ["Vocals", "guitar"]
    assert bowie.sentences[0].text == ("David Robert Jones (8 January 1947 – 10 January 2016), known professionally "
                                       "as David Bowie, was an English singer-songwriter and actor.")


def test_comments_are_not_part_of_template_names():
    # regression (full-v1 bank, 2026-12-04): "infobox writer <!-- for more information see ... -->" was its own infobox
    page = prepare("{{Infobox writer <!-- for more information see [[:Template:Infobox writer/doc]] -->\n"
                   "| spouse = {{Plainlist <!-- list -->|\n* [[Ted Hughes]]\n}}\n}}\n"
                   "'''Sylvia Plath''' was an American poet.")
    spouse = field(page, "spouse")
    assert spouse.template == "infobox writer"
    assert [l.target for _, ls in spouse.items for l in ls] == ["Ted_Hughes"]


def test_infobox_is_not_part_of_the_prose():
    for name in ["Elvis_Presley", "David_Bowie", "Alfred_Hitchcock", "Oprah_Winfrey"]:
        text = " ".join(s.text for s in lead(name).sentences)
        assert "birth_place" not in text and "{{" not in text and "|" not in text


def test_page_links_cover_the_whole_page():
    links = page_links("Intro [[Graceland]].\n== Life ==\nLater [[Jailhouse Rock (film)|Jailhouse Rock]].")
    assert links == [("Graceland", "Graceland"), ("Jailhouse Rock", "Jailhouse_Rock_(film)")]


def test_infobox_templates_keep_their_links_but_dates_and_notes_do_not():
    text, links = render("{{Medal|Gold|[[2013 World Championships in Athletics|2013 Moscow]]|[[Hammer throw]]}}",
                         infobox=True)
    assert text == "Gold 2013 Moscow Hammer throw"
    assert [l.target for l in links] == ["2013_World_Championships_in_Athletics", "Hammer_throw"]
    text, links = render("{{birth date and age|1985|8|8}} in [[Rawicz]]{{efn|see [[Note]]}}", infobox=True)
    assert text == "in Rawicz" and [l.target for l in links] == ["Rawicz"]
    # in prose, unknown templates stay dropped
    assert render("{{Medal|Gold|[[A]]}} text")[0] == "text"


def test_flag_templates_link_their_country():
    text, links = render("{{flagu|Great Britain}}", infobox=True)
    assert text == "Great Britain" and links[0].target == "Great_Britain"


def test_infobox_footnotes_are_no_evidence():
    code = prepare("{{Infobox country|currency=[[Euro]]|footnote_a=Before 2002, the [[Italian lira]].|footnotes=[[X]]"
                   "|footnote2=[[Y]]|sovereignty_note=from the [[United Kingdom]]}}\nText.")
    assert [f.param for f in code.infobox] == ["currency", "sovereignty_note"]


def test_image_flag_map_and_caption_fields_are_no_evidence():
    from relief.text import is_image_field

    code = prepare("{{Infobox country|name=Israel|image_coat=Emblem of Israel.svg|flag_p1=Flag of X.svg"
                   "|pushpin_map_caption=Location within [[Mexico]]|mapcaption=A map|symbol_type=[[Emblem of Israel|Emblem]]"
                   "|capital=[[Jerusalem]]|flag_anthem=[[Hymn]]|alt_names=Zion}}\nText.")
    assert [f.param for f in code.infobox] == ["name", "capital", "flag_anthem", "alt_names"]
    assert all(is_image_field(k) for k in ("image", "caption2", "alt_coat", "map_alt", "flag_s12", "map_caption1",
                                           "photo_caption", "seal_link", "image_map2_caption", "flag_type_article"))
    assert not any(is_image_field(k) for k in ("other_symbol", "symbol", "coat_colour", "flagship", "sealed", "mapper",
                                               "picture_format", "photo_editor", "photo_artist", "map_leader"))


def lead_texts(wikitext):
    return [s.text for s in prepare(wikitext).sentences]


def test_lead_ends_at_the_first_heading_although_a_mark_is_left_open():
    """An italic mark that is never closed made the parser put the rest of the article, headings included, into italics:
    the whole body of 17 published seeds and of "Buddhism" was read as the lead."""
    body = "\n== Life ==\nShe lived in [[Paris]], says ''Le Monde'', and ''more.\n"
    assert lead_texts("She was a ''[[painter]]." + body) == ["She was a painter."]
    page = prepare("{{Infobox artist|field=[[Painting]]}}\nShe was a ''[[painter]]." + body)
    assert [s.text for s in page.sentences] == ["She was a painter."]
    assert [f.param for f in page.infobox] == ["field"]
    for lead, end in (("She was a <small>painter.", "</small>"), ("<div>She was a painter.", "</div>"),
                      ("<onlyinclude>She was a painter.", "</onlyinclude>")):
        text = " ".join(lead_texts(f"{lead}\n== Life ==\nShe lived in Paris.{end}\n"))
        assert "painter" in text and "Paris" not in text, lead
    assert "Paris" not in " ".join(lead_texts("She painted.\n{|\n| A\n== Life ==\nShe lived in Paris.\n|}\n"))


def test_only_real_headings_end_the_lead():
    rest = " She lived in Paris.\n== Life ==\nBody."
    for before in ("She painted.<!--\n== Note ==\n-->", "She painted.<ref>\n== Note ==\n</ref>",
                   "She painted.{{efn|1=\n== Note ==\n}}", "She painted.<nowiki>\n== Note ==\n</nowiki>",
                   "She painted.<pre>\n== Note ==\n</pre>"):
        text = " ".join(lead_texts(before + rest))
        assert "Paris" in text and "Body" not in text, before
    assert lead_texts("No heading at all.") == ["No heading at all."]
    assert lead_texts("== Life ==\nBody.") == []


def test_picture_fields_of_the_chinese_infobox_are_no_evidence():
    from relief.text import is_image_field

    code = prepare("{{Infobox Chinese|pic=Yangtze (Chinese characters).svg|piccap=\"Yangtze\" in [[Chinese characters]]"
                   "|picsize=80px|t=[[X]]}}\nText.")
    assert [f.param for f in code.infobox] == ["t"]
    assert all(is_image_field(k) for k in ("pic", "pic2", "piccap", "piccap2", "pic_size", "picwidth", "picalt",
                                           "picupright", "pictooltip", "picturelegend", "picturedescription"))
    assert not any(is_image_field(k) for k in ("pictureformat", "picture_format", "pickedby", "pickups", "picks"))
