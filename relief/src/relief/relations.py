"""Inverse and symmetric properties, for the duplicate collapse of R7 (decision of 2026-12-09).

Wikidata states them on its property pages: P1696 "inverse property" (child P40 <-> parent P8810), P1647 "subproperty
of" (father P22 and mother P25 are subproperties of parent P8810) and the symmetric constraint, P2302 "property
constraint" = Q21510862 (spouse P26). Two edges of one root are one fact when they join the same two entities in
opposite directions and either the one property or its direct superproperty is the inverse of the other property or
of its direct superproperty, or both are the same symmetric property. One level only (chosen 2026-12-09): the full
chain reaches very general pairs (part of/has part, creator/significant person) and makes 5,482 pairs of the 1,499
used properties "one fact" instead of 1,612; on the pilot (187 merges) it adds only 2, both dropping a race's
"mountains classification: <cyclist>" in favour of the cyclist's "participant in" or "victory", a different fact. Symmetry is not inherited: sibling
and cousin are both subproperties of relative, yet "a sibling b" and "b cousin a" are different facts.
Without P1647, father/child (the policy's own example) would not collapse: Wikidata links child only to parent.

The list comes from the first of these sources that is available; the source is recorded with every run:
  1. dump      table `predicate_relations(property_id, kind, other_id)` in the dump's own database, filled from the
               property pages (namespace 120) of the same dump by the extended wdgb (Phase 8). Used when it exists and
               is not empty, so a 2026 database uses its own dump's statements.
  2. snapshot  the newest resources/wikidata-property-relations-<date>.tsv bundled with RELIEF. The 2023 database
               has no property statements (wdgb kept namespace 0 only), so 2023 uses a snapshot of Wikidata taken
               with `relief properties relations --fetch` and committed.
  3. fetch     neither available: the property pages are read from the Wikidata API (wbgetentities, 50 per request,
               read-only); the result is written to <runs>/property-relations/ as a new snapshot file, so the run can
               be repeated with the same list.
The API returns the same entity JSON as the dump's property pages, so `entity_rows` also defines what the Phase 8 wdgb
extension has to extract. Statements of deprecated rank are ignored. Only properties that occur on graph edges
(relief_properties, else the bundled property list) are fetched: a relation between two unused properties never fires.
(The Wikidata query service was rate-limited to 1 request/min during an outage on 2026-12-09, hence the API.)

    relief properties relations                 which source a run would use, and its size
    relief properties relations --fetch --out F take a new snapshot from Wikidata
"""
from __future__ import annotations

import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

PREFIX = "wikidata-property-relations-"
KINDS = ("inverse", "symmetric", "subproperty_of")
ENDPOINT = "https://www.wikidata.org/w/api.php"
USER_AGENT = "relief-property-relations/0.1 (research software; read-only, sequential requests)"
INVERSE_PROPERTY, SUBPROPERTY_OF, CONSTRAINT, SYMMETRIC = "P1696", "P1647", "P2302", "Q21510862"
BATCH = 50                                   # wbgetentities limit for anonymous clients


@dataclass
class Relations:
    inverse: dict = field(default_factory=lambda: defaultdict(set))
    symmetric: set = field(default_factory=set)
    parents: dict = field(default_factory=dict)            # property -> its direct superproperties
    source: str = ""

    def lifted(self, p: str) -> set:
        """The property and its direct superproperties."""
        return {p} | self.parents.get(p, set())

    def same_fact(self, p: str, q: str) -> bool:
        """(a, p, b) and (b, q, a) state one fact."""
        if p == q and p in self.symmetric:
            return True
        up_q = self.lifted(q)
        return any(self.inverse.get(x, set()) & up_q for x in self.lifted(p))


def from_rows(rows, source: str) -> Relations:
    """rows: (property_id, kind, other_id). Inverse is made mutual: Wikidata sometimes states only one direction."""
    out = Relations(source=source)
    for pid, kind, other in rows:
        if kind == "inverse" and pid.startswith("P") and other.startswith("P") and pid != other:
            out.inverse[pid].add(other)
            out.inverse[other].add(pid)
        elif kind == "symmetric" and pid.startswith("P"):
            out.symmetric.add(pid)
        elif kind == "subproperty_of" and pid.startswith("P") and other.startswith("P") and pid != other:
            out.parents.setdefault(pid, set()).add(other)
    out.inverse = dict(out.inverse)
    return out


def dump_rows(pg) -> list | None:
    """Rows of predicate_relations, or None when the database has no such table (the 2023 database)."""
    with pg.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.predicate_relations') IS NOT NULL")
        if not cursor.fetchone()[0]:
            return None
        cursor.execute("SELECT property_id, kind, other_id FROM predicate_relations")
        return [(p, k, o or "") for p, k, o in cursor.fetchall()]


def read_snapshot(path: Path) -> list:
    with open(path, encoding="utf-8", newline="") as f:
        lines = [line for line in f if not line.startswith("#")]
    return [(r["property_id"], r["kind"], r["other_id"]) for r in csv.DictReader(lines, delimiter="\t")]


def write_snapshot(rows: list, path: Path, fetched: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(f"# Wikidata property relations (P1696 inverse property; P1647 subproperty of; P2302 = Q21510862 symmetric constraint), "
                f"fetched {fetched} from {ENDPOINT} (wbgetentities)\n")
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["property_id", "kind", "other_id"])
        writer.writerows(sorted(set(rows)))


def _item_value(statement: dict) -> str | None:
    snak = statement.get("mainsnak", {})
    if statement.get("rank") == "deprecated" or snak.get("snaktype") != "value":
        return None
    return snak.get("datavalue", {}).get("value", {}).get("id")


def entity_rows(entity: dict) -> list:
    """(property_id, kind, other_id) from one property page's JSON (API or dump: the same format)."""
    pid, claims, rows = entity.get("id", ""), entity.get("claims", {}), []
    for statement in claims.get(INVERSE_PROPERTY, []):
        other = _item_value(statement)
        if other:
            rows.append((pid, "inverse", other))
    for statement in claims.get(SUBPROPERTY_OF, []):
        other = _item_value(statement)
        if other and other.startswith("P"):
            rows.append((pid, "subproperty_of", other))
    if any(_item_value(s) == SYMMETRIC for s in claims.get(CONSTRAINT, [])):
        rows.append((pid, "symmetric", ""))
    return rows


def _get(params: dict, attempts: int = 4) -> dict:
    url = ENDPOINT + "?" + urllib.parse.urlencode({**params, "format": "json", "maxlag": 5})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}),
                                        timeout=60) as response:
                data = json.load(response)
            if data.get("error", {}).get("code") != "maxlag":
                return data
            wait = 5
        except urllib.error.HTTPError as error:
            if error.code not in (429, 502, 503, 504) or attempt == attempts - 1:
                raise
            wait = int(error.headers.get("Retry-After") or 30)
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts - 1:
                raise
            wait = 30
        time.sleep(min(wait, 120))
    raise RuntimeError("Wikidata API kept asking to wait (maxlag)")


def fetch(property_ids: list) -> list:
    """The relation statements of the given properties and of all their superproperties, from Wikidata."""
    rows, done, todo = [], set(), set(property_ids)
    while todo:
        ids = sorted(todo, key=lambda p: int(p[1:]))
        done |= todo
        for start in range(0, len(ids), BATCH):
            data = _get({"action": "wbgetentities", "ids": "|".join(ids[start:start + BATCH]), "props": "claims"})
            for entity in data.get("entities", {}).values():
                rows += entity_rows(entity)
            time.sleep(1)
        todo = {o for _, kind, o in rows if kind == "subproperty_of"} - done
    return rows


def property_ids(pg) -> list:
    """Properties that occur on graph edges (relief_properties), else every item property of the bundled list."""
    if pg is not None:
        with pg.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.relief_properties') IS NOT NULL")
            if cursor.fetchone()[0]:
                cursor.execute("SELECT property_id FROM relief_properties")
                found = [r[0] for r in cursor.fetchall()]
                if found:
                    return found
    with resources.files("relief.resources").joinpath("wikidata-properties-2023.tsv").open(encoding="utf-8") as f:
        lines = [line for line in f if not line.startswith("#")]
    return [r["property_id"] for r in csv.DictReader(lines, delimiter="\t") if r["datatype"] == "WikibaseItem"]


def bundled_snapshots() -> list:
    return sorted(p for p in resources.files("relief.resources").iterdir()
                  if p.name.startswith(PREFIX) and p.name.endswith(".tsv"))


def newest_snapshot(folders: list) -> Path | None:
    found = sorted((p for folder in folders if folder and Path(folder).is_dir()
                    for p in Path(folder).glob(f"{PREFIX}*.tsv")), key=lambda p: p.name)
    return found[-1] if found else None


def load(pg, runs_dir: Path | None = None, fetcher=fetch) -> Relations:
    """dump table -> bundled snapshot -> snapshot fetched earlier into <runs>/property-relations -> fetch now."""
    rows = dump_rows(pg) if pg is not None else None
    if rows:
        return from_rows(rows, "dump table predicate_relations")
    bundled = bundled_snapshots()
    if bundled:
        return from_rows(read_snapshot(bundled[-1]), f"snapshot {bundled[-1].name} (bundled)")
    folder = Path(runs_dir) / "property-relations" if runs_dir else None
    earlier = newest_snapshot([folder])
    if earlier:
        return from_rows(read_snapshot(earlier), f"snapshot {earlier}")
    if folder is None:
        raise RuntimeError("no property relations: no dump table, no snapshot, and no runs folder to fetch into")
    fetched = time.strftime("%Y-%m-%d", time.gmtime())
    path = folder / f"{PREFIX}{fetched}.tsv"
    write_snapshot(fetcher(property_ids(pg)), path, fetched)
    return from_rows(read_snapshot(path), f"snapshot {path} (fetched now)")
