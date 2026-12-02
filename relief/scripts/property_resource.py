"""Build relief/src/relief/resources/wikidata-properties-2023.tsv from the property lists bundled with the preprocessor.

    python relief/scripts/property_resource.py          (run from the repository root)

The 2023 database's `predicates` table has labels and descriptions but no datatype or aliases; those come from
wiki-storage's wikipedia_predicates.tsv (the 2023 snapshot the Flyway migrations V5/V8 loaded). Only datatype and
aliases are taken from it: in that file some non-ASCII characters are already replaced by U+FFFD, so labels and
descriptions are read from the database instead, where the garbling (UTF-8 read as Latin-1) is repairable.
Properties of the continuation file (P11117-P12688) have no datatype or aliases there: datatype "unknown".
For newer dumps the `wdgb` namespace-120 extension replaces this file (Phase 8).
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "wiki-storage/src/main/resources"
TARGET = ROOT / "relief/src/relief/resources/wikidata-properties-2023.tsv"
sys.path.insert(0, str(ROOT / "relief/src"))

from relief.anchors import repair_title  # noqa: E402


def main() -> None:
    out, dropped = {}, 0
    with open(SOURCE / "wikipedia_predicates.tsv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            aliases = []
            # repair before stripping: a garbled character can end in \xa0 ("≠" -> "â\x89\xa0"), which strip() eats
            for alias in (repair_title(a).strip() for a in (row["aliases"] or "").split(",")):
                if not alias:
                    continue
                if "�" in alias:
                    dropped += 1
                    continue
                aliases.append(alias)
            out[row["property_id"]] = (row["Data type"] or "unknown", "|".join(aliases))
    with open(SOURCE / "wikidata_predicates_continue.tsv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            out.setdefault(row["property_id"], ("unknown", ""))
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with open(TARGET, "w", encoding="utf-8", newline="") as f:
        f.write("# Wikidata property datatypes and English aliases, 2023 snapshot (see relief/scripts/property_resource.py)\n")
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["property_id", "datatype", "aliases"])
        for pid in sorted(out, key=lambda p: int(p[1:])):
            writer.writerow([pid, *out[pid]])
    print(f"{len(out)} properties written to {TARGET.relative_to(ROOT)}; {dropped} aliases dropped (contain U+FFFD)")


if __name__ == "__main__":
    main()
