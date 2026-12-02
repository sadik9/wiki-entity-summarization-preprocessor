"""Property statistics for the template bank (Phase 2: A1 usage, A2 metadata, A6 symmetric/inverse properties).

    relief properties build [--sample 300] [--limit N]

A1  Every property that occurs on a HAS_TYPE edge (all of them are item-valued by construction), with its edge count.
    Neo4j has no index on HAS_TYPE.type, so this is one streaming pass over all edges; the same pass keeps a uniform
    random sample of up to `sample` edges per property (reservoir sampling, fixed seed).
A2  Label and description from `predicates` (garbling repaired, CSV quoting removed); datatype and aliases from the
    bundled 2023 snapshot (resources/wikidata-properties-2023.tsv).
A6  For each sampled edge (a, p, b): which edges (b, q, a) exist. symmetric_share = share of samples with (b, p, a);
    inverse shares = share of samples with (b, q, a) for q != p. R7 uses them to collapse duplicates of one fact.

Tables (rebuilt on every run):
    relief_properties(property_id, label, description, aliases, datatype, edges, sampled, symmetric_share, inverse)
    relief_property_samples(property_id, s, o)      the sampled edges (also the source of generator examples)
    relief_property_meta(key, value)                build provenance
"""
from __future__ import annotations

import csv
import io
import json
import random
import time
import zlib
from collections import Counter, defaultdict
from importlib import resources
from multiprocessing import Pool

from more_itertools import chunked

from relief.anchors import _tsv, repair_title
from relief.config import Settings
from relief.db import neo4j_driver, pg_connect

RESOURCE = "wikidata-properties-2023.tsv"
INVERSE_MIN_SHARE = 0.05          # inverse candidates below this share are not stored


def clean_text(text: str | None) -> str | None:
    """Undo the 2023 load's damage: CSV quoting left in the value ('"a ""b"" c"') and UTF-8 read as Latin-1."""
    if text is None:
        return None
    text = repair_title(text).strip()          # repair first: a garbled character can end in \xa0, which strip() eats
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].replace('""', '"')
    return text


def load_resource() -> dict[str, tuple[str, list[str]]]:
    """property id -> (datatype, aliases) from the bundled 2023 snapshot."""
    text = resources.files("relief.resources").joinpath(RESOURCE).read_text(encoding="utf-8")
    rows = csv.DictReader((line for line in io.StringIO(text) if not line.startswith("#")), delimiter="\t")
    return {r["property_id"]: (r["datatype"], [a for a in r["aliases"].split("|") if a]) for r in rows}


class Reservoir:
    """Uniform random sample of up to k items per key (Algorithm R), plus exact counts per key."""

    def __init__(self, k: int, seed: int):
        self.k = k
        self.rng = random.Random(seed)
        self.counts: Counter = Counter()
        self.samples: dict[str, list] = defaultdict(list)

    def add(self, key: str, item) -> None:
        self.counts[key] += 1
        n, sample = self.counts[key], self.samples[key]
        if len(sample) < self.k:
            sample.append(item)
        else:
            j = self.rng.randrange(n)
            if j < self.k:
                sample[j] = item


def relation_shares(samples: dict[str, list[tuple[str, str]]],
                    reverse: dict[tuple[str, str], set[str]]) -> dict[str, tuple[int, float, dict[str, float]]]:
    """p -> (sampled edges, symmetric share, {q: inverse share}) from the reverse edge types of each sample."""
    result = {}
    for p, pairs in samples.items():
        n = len(pairs)
        if not n:
            continue
        same = sum(p in reverse.get((s, o), ()) for s, o in pairs)
        others: Counter = Counter()
        for s, o in pairs:
            others.update(q for q in reverse.get((s, o), ()) if q != p)
        inverse = {q: round(c / n, 4) for q, c in others.most_common() if c / n >= INVERSE_MIN_SHARE}
        result[p] = (n, round(same / n, 4), inverse)
    return result


def name_ranges(digits: int = 3) -> list[tuple[str | None, str | None]]:
    """Ranges of entityName that together cover every string: boundaries Q1..Q9, Q10..Q99, Q100..Q999 (for 3 digits),
    sorted as strings. Each range is an index seek on WikiEntity.entityName, so ranges can be scanned in parallel."""
    bounds = sorted(f"Q{n}" for d in range(1, digits + 1) for n in range(10 ** (d - 1), 10 ** d))
    edges = [None] + bounds + [None]
    return list(zip(edges[:-1], edges[1:]))


def merge_weighted(heap: list, items: list, weight: float, k: int, rng: random.Random) -> None:
    """Efraimidis-Spirakis weighted sampling without replacement, streaming: keep the k largest u^(1/w) keys.
    A worker's reservoir item stands for weight = (edges it saw) / (items it kept) edges."""
    import heapq

    for item in items:
        key = rng.random() ** (1.0 / weight)
        if len(heap) < k:
            heapq.heappush(heap, (key, item))
        elif key > heap[0][0]:
            heapq.heapreplace(heap, (key, item))


def _scan_range(task) -> tuple[Counter, dict[str, list], int]:
    """Exact counts and a reservoir per property for the edges whose start node's name lies in [lo, hi)."""
    lo, hi, sample, seed = task
    settings = Settings.from_env()
    where = " AND ".join(c for c in ("a.entityName >= $lo" if lo else "", "a.entityName < $hi" if hi else "") if c)
    query = (f"MATCH (a:WikiEntity) WHERE {where or 'true'} MATCH (a)-[e:HAS_TYPE]->(b) "
             "RETURN a.entityName AS s, e.type AS p, elementId(b) AS o")
    reservoir = Reservoir(sample, zlib.crc32(f"{seed}|{lo}|{hi}".encode()))     # reproducible across processes
    n = 0
    with neo4j_driver(settings) as driver, driver.session(database="neo4j", fetch_size=20_000) as session:
        for s, p, o in session.run(query, lo=lo, hi=hi):
            n += 1
            reservoir.add(p, (s, o))
    return reservoir.counts, dict(reservoir.samples), n


def resolve_element_ids(driver, element_ids, batch: int = 5000) -> dict[str, str]:
    result = {}
    with driver.session(database="neo4j") as session:
        for chunk in chunked(sorted(set(element_ids)), batch):
            for r in session.run("UNWIND $ids AS i MATCH (n) WHERE elementId(n) = i RETURN i, n.entityName AS name",
                                 ids=chunk):
                result[r["i"]] = r["name"]
    return result


def reverse_types(driver, pairs, batch: int = 5000) -> dict[tuple[str, str], set[str]]:
    """(s, o) -> types of the edges o -> s (index seeks on entityName, both ends)."""
    result: dict[tuple[str, str], set[str]] = {}
    with driver.session(database="neo4j") as session:
        for chunk in chunked(sorted(set(pairs)), batch):
            for r in session.run(
                    "UNWIND $pairs AS pr MATCH (b:WikiEntity {entityName: pr[1]})-[e:HAS_TYPE]->"
                    "(a:WikiEntity {entityName: pr[0]}) RETURN pr[0] AS s, pr[1] AS o, collect(e.type) AS types",
                    pairs=[list(p) for p in chunk]):
                result[(r["s"], r["o"])] = set(r["types"])
    return result


def build(settings: Settings, sample: int = 300, workers: int = 16, max_ranges: int | None = None, seed: int = 2026) -> dict:
    """max_ranges: scan only the first N name ranges (smoke test)."""
    start = time.time()
    ranges = name_ranges()
    tasks = [(lo, hi, sample, seed) for lo, hi in ranges][:max_ranges]
    counts: Counter = Counter()
    heaps: dict[str, list] = defaultdict(list)
    rng = random.Random(seed)
    n = 0
    print(f"{len(tasks)} name ranges, {workers} workers", flush=True)
    with Pool(workers) as pool:
        # imap (ordered), so the merge consumes random numbers in the same order on every run
        for done, (range_counts, range_samples, range_n) in enumerate(pool.imap(_scan_range, tasks), 1):
            n += range_n
            counts.update(range_counts)
            for p, items in range_samples.items():
                merge_weighted(heaps[p], items, range_counts[p] / len(items), sample, rng)
            if done % 50 == 0 or done == len(tasks):
                print(f"  {done}/{len(tasks)} ranges, {n:,} edges, {len(counts):,} properties, "
                      f"{time.time() - start:.0f}s", flush=True)
    scan_seconds = time.time() - start
    with neo4j_driver(settings) as driver:
        names = resolve_element_ids(driver, {o for h in heaps.values() for _, (_, o) in h})
        samples = {p: [(s, names[o]) for _, (s, o) in sorted(h, reverse=True) if o in names and names[o] != s]
                   for p, h in heaps.items()}
        pairs = [pair for pairs in samples.values() for pair in pairs]
        reverse = reverse_types(driver, pairs)
    reservoir = Reservoir(sample, seed)          # the merged result, in the shape the rest of build() reads
    reservoir.counts, reservoir.samples = counts, samples
    limit = max_ranges
    shares = relation_shares(reservoir.samples, reverse)
    snapshot = load_resource()

    pids = sorted(reservoir.counts, key=lambda p: (-reservoir.counts[p], p))
    with pg_connect(settings) as pg, pg.cursor() as cursor:
        cursor.execute("SELECT property_id, property_label, description FROM predicates WHERE property_id = ANY(%s)",
                       (pids,))
        meta = {pid: (clean_text(label), clean_text(desc)) for pid, label, desc in cursor.fetchall()}
        cursor.execute("DROP TABLE IF EXISTS relief_properties")
        cursor.execute("CREATE TABLE relief_properties (property_id text PRIMARY KEY, label text, description text, "
                       "aliases text, datatype text, edges bigint, sampled integer, symmetric_share real, inverse jsonb)")
        buffer = io.StringIO()
        for pid in pids:
            label, desc = meta.get(pid, (None, None))
            datatype, aliases = snapshot.get(pid, ("missing", []))
            sampled, symmetric, inverse = shares.get(pid, (0, 0.0, {}))
            buffer.write("\t".join([pid, _tsv(label or "") or "\\N", _tsv(desc or "") or "\\N", _tsv("|".join(aliases)),
                                    datatype, str(reservoir.counts[pid]), str(sampled), str(symmetric),
                                    _tsv(json.dumps(inverse))]) + "\n")
        buffer.seek(0)
        cursor.copy_expert("COPY relief_properties FROM STDIN", buffer)
        cursor.execute("DROP TABLE IF EXISTS relief_property_samples")
        cursor.execute("CREATE TABLE relief_property_samples (property_id text, s text, o text)")
        buffer = io.StringIO()
        for pid, sample_pairs in reservoir.samples.items():
            for s, o in sample_pairs:
                buffer.write(f"{pid}\t{s}\t{o}\n")
        buffer.seek(0)
        cursor.copy_expert("COPY relief_property_samples FROM STDIN", buffer)
        cursor.execute("CREATE INDEX relief_property_samples_pid ON relief_property_samples (property_id)")
        datatypes = Counter(snapshot.get(p, ("missing", []))[0] for p in pids)
        stats = {"edges": n, "properties": len(pids), "sample_per_property": sample, "seed": seed,
                 "name_ranges": len(tasks), "workers": workers,
                 "sampled_edges": len(pairs), "sampled_with_reverse_edge": sum(bool(v) for v in reverse.values()),
                 "datatypes": dict(datatypes), "without_label": sum(1 for p in pids if not meta.get(p, (None,))[0]),
                 "scan_seconds": round(scan_seconds), "seconds": round(time.time() - start),
                 "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "git_commit": settings.git_commit,
                 "complete": limit is None}
        cursor.execute("CREATE TABLE IF NOT EXISTS relief_property_meta (key text PRIMARY KEY, value text)")
        cursor.execute("TRUNCATE relief_property_meta")
        for key, value in stats.items():
            cursor.execute("INSERT INTO relief_property_meta VALUES (%s, %s)",
                           (key, json.dumps(value) if isinstance(value, dict) else str(value)))
        pg.commit()
    return stats
