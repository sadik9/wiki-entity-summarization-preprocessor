"""Infobox field statistic (Phase 2, B): how often a link in infobox field F of template T coincides with a Wikidata
edge (root, p, link) or (link, p, root). A logged diagnostic only: it never decides acceptance (policy §7). It tells
which fields have one clear meaning, which is what the Plan-A premise phrasings may reword (decision 2026-12-02).

    relief infobox-stats build --workers 32 [--every N] [--max-pages N]

Tables (rebuilt on every run):
    relief_infobox_fields(template, field, field_example, pages, pages_with_link, links, links_resolved)
    relief_infobox_field_stats(template, field, property, direction, pages_match, links_match, share, wilson_lb)
        share = pages_match / pages_with_link; direction 'out' = root -p-> link, 'in' = link -p-> root
    relief_infobox_meta(key, value)
"""
from __future__ import annotations

import io
import math
import re
import time
from collections import Counter
from multiprocessing import Pool

import mwparserfromhell as mwp
from more_itertools import chunked

from relief.anchors import _tsv
from relief.config import Settings
from relief.db import neo4j_driver, pg_connect
from relief.text import _infobox_fields, _infoboxes

HEADING = re.compile(r"^=+[^=\n].*?=+[ \t]*$", re.M)


def lead_wikitext(wikitext: str) -> str:
    """Wikitext before the first section heading (cheaper than parsing the whole page)."""
    match = HEADING.search(wikitext)
    return wikitext[:match.start()] if match else wikitext


def normalize_field(param: str) -> str:
    """'birth_place' -> 'birthplace', 'notable_works' = 'notableworks', 'spouse2' -> 'spouse'."""
    return re.sub(r"\d+$", "", re.sub(r"[_\s-]+", "", param.lower())) or param.lower()


def page_field_links(wikitext: str) -> list[tuple[str, str, str, list[str]]]:
    """(template, normalised field, raw field, [link targets]) for every infobox field of the lead."""
    code = mwp.parse(lead_wikitext(wikitext))
    out = []
    for box in _infoboxes(code):
        for f in _infobox_fields(box):
            out.append((f.template, normalize_field(f.param), f.param, [l.target for _, ls in f.items for l in ls]))
    return out


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / (1 + z * z / n)


def count_page(root: str, fields, title_qid: dict[str, str], edges: dict[tuple[str, str], list[tuple[str, str]]],
               counts: Counter) -> None:
    """Add one page's counts. edges[(root, qid)] = [(property, direction)]."""
    seen_field, seen_match = set(), set()
    for template, field, raw, targets in fields:
        key = (template, field)
        counts[("raw", template, field, raw)] += 1
        qids = [title_qid[t] for t in targets if t in title_qid]
        if key not in seen_field:
            seen_field.add(key)
            counts[("field", template, field)] += 1
        counts[("links", template, field)] += len(targets)
        counts[("resolved", template, field)] += len(qids)
        if qids and ("linked", template, field) not in seen_field:
            seen_field.add(("linked", template, field))
            counts[("linked", template, field)] += 1
        for qid in qids:
            for prop, direction in edges.get((root, qid), ()):
                counts[("match_links", template, field, prop, direction)] += 1
                if (key, prop, direction) not in seen_match:
                    seen_match.add((key, prop, direction))
                    counts[("match_pages", template, field, prop, direction)] += 1


def _edges_between(driver, pairs) -> dict[tuple[str, str], list[tuple[str, str]]]:
    result: dict[tuple[str, str], list[tuple[str, str]]] = {}
    with driver.session(database="neo4j") as session:
        for chunk in chunked(sorted(set(pairs)), 5000):
            for r in session.run(
                    "UNWIND $pairs AS pr MATCH (a:WikiEntity {entityName: pr[0]})-[e:HAS_TYPE]-"
                    "(b:WikiEntity {entityName: pr[1]}) "
                    "RETURN pr[0] AS r, pr[1] AS q, e.type AS p, startNode(e) = a AS out", pairs=[list(p) for p in chunk]):
                result.setdefault((r["r"], r["q"]), []).append((r["p"], "out" if r["out"] else "in"))
    return result


def _work(task) -> tuple[int, int]:
    first, last, every = task
    settings = Settings.from_env()
    pages = []
    with pg_connect(settings) as pg:
        with pg.cursor(name=f"ib_{first}") as cursor:
            cursor.itersize = 500
            cursor.execute(
                "SELECT t.wikidata_id, wp.content FROM wikipedia_pages wp "
                "JOIN relief_titles t ON t.page_id = wp.id AND t.is_article "
                "WHERE wp.id BETWEEN %s AND %s AND wp.id %% %s = 0", (first, last, every))
            for root, content in cursor:
                if content and "nfobox" in content:
                    fields = page_field_links(content)
                    if fields:
                        pages.append((root, fields))
        titles = {t for _, fields in pages for *_, targets in fields for t in targets}
        title_qid = {}
        with pg.cursor() as cursor:
            for chunk in chunked(sorted(titles), 5000):
                cursor.execute("SELECT title, wikidata_id FROM relief_titles WHERE title = ANY(%s) ORDER BY is_article",
                               (list(chunk),))
                title_qid.update(dict(cursor.fetchall()))
        pairs = {(root, title_qid[t]) for root, fields in pages for *_, targets in fields for t in targets
                 if t in title_qid and title_qid[t] != root}
        with neo4j_driver(settings) as driver:
            edges = _edges_between(driver, pairs)
        counts: Counter = Counter()
        for root, fields in pages:
            count_page(root, fields, title_qid, edges, counts)
        buffer = io.StringIO()
        for key, n in counts.items():
            kind, template, field, *rest = key
            a = rest[0] if rest else ""
            b = rest[1] if len(rest) > 1 else ""
            buffer.write(f"{kind}\t{_tsv(template)}\t{_tsv(field)}\t{_tsv(a)}\t{b}\t{n}\n")
        buffer.seek(0)
        with pg.cursor() as cursor:
            cursor.copy_expert("COPY relief_infobox_raw (kind, template, field, a, b, n) FROM STDIN", buffer)
        pg.commit()
    return len(pages), len(pairs)


def build(settings: Settings, workers: int = 16, pages_per_task: int = 20_000, every: int = 1,
          max_pages: int | None = None) -> dict:
    start = time.time()
    with pg_connect(settings) as pg, pg.cursor() as cursor:
        cursor.execute("DROP TABLE IF EXISTS relief_infobox_raw")
        cursor.execute("CREATE UNLOGGED TABLE relief_infobox_raw (kind text, template text, field text, a text, "
                       "b text, n bigint)")
        cursor.execute("SELECT id FROM wikipedia_pages WHERE id %% %s = 0 ORDER BY id", (every,))
        ids = [row[0] for row in cursor.fetchall()][:max_pages]
        pg.commit()
    tasks = [(ids[i], ids[min(i + pages_per_task, len(ids)) - 1], every) for i in range(0, len(ids), pages_per_task)]
    print(f"{len(ids):,} pages (every {every}) in {len(tasks)} tasks, {workers} workers", flush=True)
    with_infobox = 0
    with Pool(workers) as pool:
        for done, (n_pages, _) in enumerate(pool.imap_unordered(_work, tasks), 1):
            with_infobox += n_pages
            if done % 10 == 0 or done == len(tasks):
                print(f"  {done}/{len(tasks)} tasks, {with_infobox:,} pages with infobox fields, "
                      f"{time.time() - start:.0f}s", flush=True)

    with pg_connect(settings) as pg, pg.cursor() as cursor:
        cursor.execute("CREATE TEMP TABLE agg AS SELECT kind, template, field, a, b, sum(n)::bigint AS n "
                       "FROM relief_infobox_raw GROUP BY kind, template, field, a, b")
        # temp tables are never auto-analyzed: without statistics the planner picked nested loops over millions of
        # rows (the first full run sat > 35 min in the next statement)
        cursor.execute("CREATE INDEX ON agg (kind, template, field)")
        cursor.execute("ANALYZE agg")
        cursor.execute("DROP TABLE IF EXISTS relief_infobox_fields")
        cursor.execute(
            "CREATE TABLE relief_infobox_fields AS "
            "WITH example AS (SELECT DISTINCT ON (template, field) template, field, a FROM agg WHERE kind = 'raw' "
            "                 ORDER BY template, field, n DESC, a), "
            " linked AS (SELECT template, field, n FROM agg WHERE kind = 'linked'), "
            " links AS (SELECT template, field, n FROM agg WHERE kind = 'links'), "
            " resolved AS (SELECT template, field, n FROM agg WHERE kind = 'resolved') "
            "SELECT f.template, f.field, e.a AS field_example, f.n AS pages, coalesce(l.n, 0) AS pages_with_link, "
            " coalesce(k.n, 0) AS links, coalesce(s.n, 0) AS links_resolved "
            "FROM agg f "
            "LEFT JOIN example e ON e.template = f.template AND e.field = f.field "
            "LEFT JOIN linked l ON l.template = f.template AND l.field = f.field "
            "LEFT JOIN links k ON k.template = f.template AND k.field = f.field "
            "LEFT JOIN resolved s ON s.template = f.template AND s.field = f.field "
            "WHERE f.kind = 'field'")
        cursor.execute("CREATE INDEX ON relief_infobox_fields (template, field)")
        cursor.execute("ANALYZE relief_infobox_fields")
        cursor.execute("DROP TABLE IF EXISTS relief_infobox_field_stats")
        cursor.execute(
            "CREATE TABLE relief_infobox_field_stats AS "
            "SELECT m.template, m.field, m.a AS property, m.b AS direction, m.n AS pages_match, "
            " coalesce(ml.n, 0) AS links_match, f.pages_with_link, "
            " CASE WHEN f.pages_with_link > 0 THEN m.n::real / f.pages_with_link END AS share, 0::real AS wilson_lb "
            "FROM agg m JOIN relief_infobox_fields f ON f.template = m.template AND f.field = m.field "
            "LEFT JOIN (SELECT template, field, a, b, n FROM agg WHERE kind = 'match_links') ml "
            " ON ml.template = m.template AND ml.field = m.field AND ml.a = m.a AND ml.b = m.b "
            "WHERE m.kind = 'match_pages'")
        # Wilson score interval, lower end, z = 1.96 (same formula as wilson_lower())
        cursor.execute(
            "UPDATE relief_infobox_field_stats SET wilson_lb = (share + 1.9208 / pages_with_link "
            " - 1.96 * sqrt(share * (1 - share) / pages_with_link + 0.9604 / (pages_with_link::real ^ 2))) "
            " / (1 + 3.8416 / pages_with_link) WHERE pages_with_link > 0")
        cursor.execute("CREATE INDEX relief_infobox_field_stats_tf ON relief_infobox_field_stats (template, field)")
        cursor.execute("DROP TABLE relief_infobox_raw")
        cursor.execute("SELECT count(*), coalesce(sum(pages), 0) FROM relief_infobox_fields")
        n_fields, field_pages = cursor.fetchone()
        stats = {"pages_scanned": len(ids), "every": every, "pages_with_infobox_fields": with_infobox,
                 "template_fields": n_fields, "field_occurrences": int(field_pages),
                 "seconds": round(time.time() - start), "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "git_commit": settings.git_commit, "complete": max_pages is None and every == 1}
        cursor.execute("CREATE TABLE IF NOT EXISTS relief_infobox_meta (key text PRIMARY KEY, value text)")
        cursor.execute("TRUNCATE relief_infobox_meta")
        for key, value in stats.items():
            cursor.execute("INSERT INTO relief_infobox_meta VALUES (%s, %s)", (key, str(value)))
        pg.commit()
    return stats
