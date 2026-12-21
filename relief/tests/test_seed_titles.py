import csv
import importlib.util
from pathlib import Path

from relief.seeds import SEED_COLUMNS, clean_title, from_titles, write_seeds


def test_clean_title_matches_the_title_table():
    assert clean_title("\u200efrench  Revolution\u200e ") == "French_Revolution"
    assert clean_title("2023 in film") == "2023_in_film" and clean_title("") == ""


def test_titles_become_seeds_and_problems_are_listed(tmp_path):
    known = {"Water": "Q283", "H2O": "Q283", "Mars": "Q111"}
    rows = [{"title": "water", "category": "Science"}, {"title": "H2O", "category": "Chemistry"},
            {"title": "Mars", "category": "Science"}, {"title": "Nowhere", "category": "Science"},
            {"title": "Odd title", "category": "Arts", "qid": "Q9"}]
    seeds, report = from_titles(rows, lambda titles: {t: known[t] for t in titles if t in known}, "Vital3")
    assert [(s["qid"], s["name"], s["seed_sets"], s["categories"]) for s in seeds] == [
        ("Q283", "Water", "Vital3", "Science|Chemistry"), ("Q111", "Mars", "Vital3", "Science"),
        ("Q9", "Odd_title", "Vital3", "Arts")]
    assert report["unresolved"] == ["Nowhere"] and report["duplicates"][0]["title"] == "H2O"
    write_seeds(seeds, tmp_path / "s.csv")
    with open(tmp_path / "s.csv", encoding="utf-8") as f:
        assert next(csv.reader(f)) == SEED_COLUMNS
    with open(Path(__file__).parents[1] / "seeds" / "wikies_seeds.csv", encoding="utf-8") as f:
        assert next(csv.reader(f)) == SEED_COLUMNS                      # `relief stats` reads the same columns


def test_vital_articles_page_is_parsed_by_topic():
    path = Path(__file__).parents[1] / "scripts" / "vital_articles.py"
    if not path.exists():                                               # the Docker image has no scripts/
        return
    spec = importlib.util.spec_from_file_location("vital_articles", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    page = ("==Summary==\n# [[Not this]]\n=Current total=\n==People (2 articles)==\n# [[Marie Curie]]\n"
            "==History (2 articles)==\n===General===\n# {{Icon|GA}} [[World War II|WWII]]\n* [[JainDharma (Jainism)]]\n"
            "=See also=\n* [[Nor this]]\n")
    assert module.parse(page, {"People"}) == [{"title": "World War II", "category": "History"},
                                              {"title": "Jainism", "category": "History"}]


def test_seed_files_saved_by_excel_are_read(tmp_path):
    from relief.align import read_seeds

    (tmp_path / "s.csv").write_text("qid;name\nQ1;A\nQ2;B\n", encoding="utf-8-sig")
    assert read_seeds(tmp_path / "s.csv") == ["Q1", "Q2"]
