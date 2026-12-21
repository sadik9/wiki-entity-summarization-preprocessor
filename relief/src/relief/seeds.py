"""Pilot seed selection: a small, stratified, reproducible sample of the WikES seed sets."""
from __future__ import annotations

import csv
import random
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

# WikES seed set number -> dataset name (wiki-entity-summarization/data/seed_nodes/<n>/<n>.csv)
SEED_SETS = {1: "WikiLitArt", 2: "WikiCinema", 3: "WikiPro", 4: "WikiProFem"}


def read_seed_set(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [{"qid": r["wikidata_code"].strip(), "name": r["name"], "category": r["level3_main_occ"]}
                for r in csv.DictReader(f)]


def allocate(sizes: dict[str, int], total: int) -> dict[str, int]:
    """At least one per category, the rest in proportion to size (largest remainder)."""
    if total < len(sizes):
        raise ValueError(f"cannot give each of {len(sizes)} categories a seed with only {total}")
    share = {c: 1 for c in sizes}
    rest = total - len(sizes)
    weight = sum(sizes.values())
    exact = {c: rest * n / weight for c, n in sizes.items()}
    for c in sizes:
        share[c] += int(exact[c])
    leftover = total - sum(share.values())
    for c in sorted(sizes, key=lambda c: (exact[c] - int(exact[c]), sizes[c]), reverse=True)[:leftover]:
        share[c] += 1
    return share


def select_pilot(seed_sets: dict[str, list[dict]], per_set: dict[str, int], rng_seed: int = 2026) -> list[dict]:
    rng = random.Random(rng_seed)
    chosen: list[dict] = []
    taken: set[str] = set()
    for set_name, rows in seed_sets.items():
        by_category: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            by_category[row["category"]].append(row)
        quota = allocate({c: len(v) for c, v in by_category.items()}, per_set[set_name])
        for category in sorted(by_category):
            pool = [r for r in by_category[category] if r["qid"] not in taken]
            rng.shuffle(pool)
            for row in pool[:quota[category]]:
                taken.add(row["qid"])
                chosen.append({**row, "seed_set": set_name})
    return chosen


def usage_roots(seed_sets: dict[str, list[dict]], article_qids: list[str], classes_of, n_random: int = 1000,
                rng_seed: int = 2026, excluded_classes: frozenset = frozenset()) -> list[dict]:
    """Roots for the template-bank usage weights (Phase 2, A7): every unique seed of the WikES seed sets, plus
    n_random random articles that aren't seeds and aren't Wikimedia-internal or list-like pages (policy §5).
    classes_of(qids) -> {qid: P31 classes}; drawn in rounds until n_random are found."""
    rows, taken = [], set()
    for set_name, seeds in seed_sets.items():
        for row in seeds:
            if row["qid"] not in taken:
                taken.add(row["qid"])
                rows.append({"qid": row["qid"], "name": row["name"], "seed_set": set_name, "category": row["category"]})
    pool = sorted(set(article_qids) - taken)
    random.Random(rng_seed).shuffle(pool)
    found, start = [], 0
    while len(found) < n_random and start < len(pool):
        batch = pool[start:start + 2 * (n_random - len(found))]
        start += len(batch)
        classes = classes_of(batch)
        found += [q for q in batch if not (classes.get(q, set()) & excluded_classes)]
    rows += [{"qid": q, "name": "", "seed_set": "random", "category": ""} for q in found[:n_random]]
    return rows


SEED_COLUMNS = ["qid", "name", "seed_sets", "categories"]          # the columns of seeds/wikies_seeds.csv


def clean_title(title: str) -> str:
    """A Wikipedia title as relief_titles stores it: no invisible characters, underscores, first letter upper case."""
    title = "".join(c for c in title if unicodedata.category(c) != "Cf")
    title = re.sub(r"[\s_]+", "_", title.strip()).strip("_")
    return title[:1].upper() + title[1:]


def from_titles(rows: list[dict], resolve, seed_set: str) -> tuple[list[dict], dict]:
    """Seed rows from Wikipedia titles. rows: {title, category?, qid?}; resolve(titles) -> {title: qid} (articles and
    redirects). A qid given in the row wins, for titles the lookup can't find. A repeated root is kept once."""
    titles = [clean_title(r["title"]) for r in rows]
    found = resolve([t for t, r in zip(titles, rows) if not (r.get("qid") or "").strip()])
    seeds, unresolved, duplicates = {}, [], []
    for title, row in zip(titles, rows):
        qid = (row.get("qid") or "").strip() or found.get(title)
        category = (row.get("category") or "").strip()
        if not qid:
            unresolved.append(title)
        elif qid in seeds:
            duplicates.append({"title": title, "qid": qid, "kept": seeds[qid]["name"]})
            if category and category not in seeds[qid]["categories"].split("|"):
                seeds[qid]["categories"] = "|".join(filter(None, [seeds[qid]["categories"], category]))
        else:
            seeds[qid] = {"qid": qid, "name": title, "seed_sets": seed_set, "categories": category}
    return list(seeds.values()), {"titles": len(rows), "seeds": len(seeds), "unresolved": unresolved,
                                  "duplicates": duplicates}


def write_seeds(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SEED_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_pilot(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["qid", "name", "seed_set", "category"])
        writer.writeheader()
        writer.writerows({k: r[k] for k in writer.fieldnames} for r in rows)
