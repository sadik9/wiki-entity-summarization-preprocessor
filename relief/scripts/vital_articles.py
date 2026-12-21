"""Seed titles from a Wikipedia "Vital articles" page: title and topic (its level-2 heading), as CSV.

    python scripts/vital_articles.py --out seeds/vital3_titles.csv
    relief seeds from-titles --titles seeds/vital3_titles.csv --seed-set Vital3 --out seeds/vital3_seeds.csv

Default: level 3 as it was on the dump date (revision 1152610500, 2023-05-01 08:03 UTC, 999 articles), without the 112
articles about people. In that revision Jainism is listed as "JainDharma (Jainism)", a title that doesn't exist.
Needs only the standard library. --wikitext reads a saved page instead of asking Wikipedia.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import urllib.parse
import urllib.request

REVISION = 1152610500
RENAME = {"JainDharma (Jainism)": "Jainism"}


def fetch(revision: int) -> str:
    query = urllib.parse.urlencode({"action": "query", "prop": "revisions", "revids": revision, "rvprop": "content",
                                    "rvslots": "main", "format": "json", "formatversion": 2})
    request = urllib.request.Request(f"https://en.wikipedia.org/w/api.php?{query}",
                                     headers={"User-Agent": "relief-seed-script/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        page = json.load(response)["query"]["pages"][0]
    return page["revisions"][0]["slots"]["main"]["content"]


def parse(wikitext: str, drop: set[str] = frozenset()) -> list[dict]:
    """The first link of every list entry under a level-2 heading; the introduction and "See also" have none."""
    rows, topic = [], None
    for line in wikitext.splitlines():
        heading = re.match(r"^(=+)(?!=)(.*?)=+\s*$", line)
        if heading:
            name = re.sub(r"\{\{.*?\}\}|\(.*?\)", "", heading[2]).strip()
            if len(heading[1]) == 1:
                topic = None
            elif len(heading[1]) == 2:
                topic = None if name == "Summary" else name
            continue
        link = re.search(r"\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]", line) if topic and re.match(r"^[#*]", line) else None
        if link and topic not in drop:
            title = link[1].strip()
            rows.append({"title": RENAME.get(title, title), "category": topic})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--revision", type=int, default=REVISION)
    parser.add_argument("--wikitext", help="a saved page source, instead of downloading the revision")
    parser.add_argument("--drop-topic", action="append", default=None, help="default: People")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.wikitext:
        with open(args.wikitext, encoding="utf-8") as f:
            text = f.read()
    else:
        text = fetch(args.revision)
    rows = parse(text, set(args.drop_topic or ["People"]))
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["title", "category"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} titles written to {args.out}")


if __name__ == "__main__":
    main()
