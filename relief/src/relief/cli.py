"""Command line entry point: `relief <command>` (also the Docker image's entrypoint)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from relief.config import Settings


def _share(text: str) -> float:
    """An argument between 0 and 1: a τ, a precision or a recall."""
    value = float(text)
    if not 0 <= value <= 1:                                               # also refuses nan
        raise argparse.ArgumentTypeError(f"{text} doesn't lie between 0 and 1")
    return value


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text} isn't at least 1")
    return value


def _variant(text: str) -> str:
    """A folder name inside <run>/summaries/: an empty one would mean the ground truth itself."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", text):
        raise argparse.ArgumentTypeError(f"{text!r} isn't a name of letters, digits, '.', '_' and '-'")
    return text


def _check(args, settings: Settings) -> int:
    from relief.checks import run_checks

    results = run_checks(settings, args.only)
    if args.json:
        print(json.dumps([{"name": r.name, "ok": r.ok, "details": r.details} for r in results], indent=2, default=str))
    else:
        for result in results:
            print(f"[{'OK' if result.ok else 'FAIL'}] {result.name}")
            for key, value in result.details.items():
                print(f"    {key}: {value}")
    return 0 if all(r.ok for r in results) else 1


def _titles_build(args, settings: Settings) -> int:
    from relief.anchors import build_titles

    print(json.dumps(build_titles(settings), indent=2))
    return 0


def _anchors_build(args, settings: Settings) -> int:
    from relief.anchors import build

    print(json.dumps(build(settings, args.workers, args.pages_per_task, args.max_pages,
                           args.aggregate_workers, args.aggregate_mem), indent=2))
    return 0


def _properties_build(args, settings: Settings) -> int:
    from relief.properties import build

    print(json.dumps(build(settings, args.sample, args.workers, args.max_ranges, args.seed), indent=2))
    return 0


def _templates_generate(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.db import pg_connect
    from relief.templates import generate, usage_from_run

    with pg_connect(settings) as pg:
        if args.properties:
            pids = args.properties
        else:
            with pg.cursor() as cursor:
                cursor.execute("SELECT property_id FROM relief_properties ORDER BY edges DESC, property_id")
                by_edges = [row[0] for row in cursor.fetchall()]
            if args.usage_run:
                usage = usage_from_run(Path(settings.runs_dir) / args.usage_run)
                per_property = {}
                for (pid, _), n in usage.items():
                    per_property[pid] = per_property.get(pid, 0) + n
                # used properties first (by instances), then the rest by graph-wide edge count
                rank = {p: i for i, p in enumerate(by_edges)}
                pids = sorted(by_edges, key=lambda p: (-per_property.get(p, 0), rank[p]))
            else:
                pids = by_edges
            pids = pids[:args.top] if args.top else pids
        manifest = generate(pg, Path(args.out), pids, settings.git_commit, args.batch_size)
    print(json.dumps(manifest, indent=2))
    return 0


def _read_instances(settings: Settings, run_id: str | None) -> list[dict] | None:
    from pathlib import Path

    if not run_id:
        return None
    with open(Path(settings.runs_dir) / run_id / "instances.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _templates_check(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.db import pg_connect
    from relief.nli import NliScorer
    from relief.template_checks import check

    scorer = NliScorer(device=settings.device)
    with pg_connect(settings) as pg:
        summary = check(pg, scorer, Path(args.bank), _read_instances(settings, args.usage_run))
    print(json.dumps(summary, indent=2))
    return 0


def _score(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.db import pg_connect
    from relief.scoring import score_run

    with pg_connect(settings) as pg:
        manifest = score_run(pg, Path(settings.runs_dir) / args.run_id, Path(args.bank),
                             Path(args.baseline_bank) if args.baseline_bank else None, args.model,
                             settings.git_commit, settings.device, args.batch_size, args.dtype)
    print(json.dumps(manifest, indent=2))
    return 0 if not manifest["missing_properties"] else 1


def _properties_relations(args, settings: Settings) -> int:
    import time
    from pathlib import Path

    from relief import relations
    from relief.db import pg_connect

    if args.fetch:
        if not args.out:
            print("--fetch needs --out", file=sys.stderr)
            return 2
        rows = relations.fetch()
        relations.write_snapshot(rows, Path(args.out), time.strftime("%Y-%m-%d", time.gmtime()))
        loaded = relations.from_rows(rows, args.out)
        print(json.dumps({"written": args.out, "rows": len(set(rows))}, indent=2))
    else:
        with pg_connect(settings) as pg:
            loaded = relations.load(pg, settings.runs_dir)
        print(json.dumps({"source": loaded.source}, indent=2))
    print(json.dumps({"inverse_properties": len(loaded.inverse), "symmetric_properties": len(loaded.symmetric)},
                     indent=2))
    return 0


def _summarise(args, settings: Settings) -> int:
    from pathlib import Path

    from relief import relations
    from relief.db import pg_connect
    from relief.summaries import summarise

    with pg_connect(settings) as pg:
        loaded = relations.load(pg, settings.runs_dir)
        result = summarise(pg, Path(settings.runs_dir) / args.run_id, Path(args.bank), loaded, settings.git_commit,
                           model=args.model, tau=args.tau, aggregation=args.aggregation, write_db=not args.no_db,
                           templates=args.templates, variant=args.variant)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _run_context(args) -> tuple[list, dict, dict]:
    """The instances of a run, its roots (roots.jsonl next to them) and the topic of each root (--seeds)."""
    from pathlib import Path

    from relief.csvio import read_jsonl, read_table
    from relief.evaluate import INSTANCE_FIELDS

    instances = read_jsonl(args.instances, INSTANCE_FIELDS)
    roots, topics = {}, {}
    reports = Path(args.instances).with_name("roots.jsonl")
    if reports.exists():
        roots = {r["root"]: r for r in read_jsonl(reports, ("root",))}
    else:
        print(f"no {reports.name} next to the instances: the results by infobox and edges stay 'unknown'", file=sys.stderr)
    if args.seeds:
        topics = {r["qid"]: r["categories"].split("|")[0] for r in read_table(args.seeds, ("qid", "categories"))}
    else:
        print("no --seeds: the results by topic stay empty", file=sys.stderr)
    return instances, roots, topics


def _compare(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.compare import compare, parse_system
    from relief.csvio import read_jsonl

    systems = [parse_system(s) for s in args.system]
    if len(args.bank) > 2:
        raise ValueError("--bank: give one bank (reviewed or not) or two (the older and the newer version)")
    instances, roots, topics = _run_context(args)
    reference = read_jsonl(args.reference, ("predicate", "root_is_subject")) if args.reference else None
    summary = compare(Path(args.gold_dir), instances, systems, Path(args.out), args.final, roots, topics,
                      [Path(b) for b in args.bank], reference, args.borderline_word.lower())
    print(json.dumps(summary["figures"], indent=2, ensure_ascii=False))
    return 0


def _gold_label_count(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.csvio import read_jsonl
    from relief.evaluate import INSTANCE_FIELDS
    from relief.label_count import label_count

    rows = label_count(Path(args.gold_dir), read_jsonl(args.instances, INSTANCE_FIELDS), Path(args.scores), args.sizes, args.draws, args.precision_target,
                       args.min_recall, args.templates, args.aggregation)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _evaluate(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.evaluate import evaluate

    instances, roots, topics = _run_context(args)
    templates, aggregation, guard = args.setting.split("/")
    summary = evaluate(Path(args.gold_dir), instances, [Path(s) for s in args.scores], Path(args.out),
                       args.precision_target, args.min_recall, tuple(args.tau), args.final, roots, topics,
                       (templates, aggregation, None if guard == "none" else float(guard)), args.stability)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def _write_sheet(path, rows: list[dict], columns: list[str]) -> None:
    import csv

    with open(path, "w", encoding="utf-8-sig", newline="") as f:          # BOM: Excel opens it as UTF-8
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _templates_new_version(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.review import new_version

    print(json.dumps(new_version(Path(args.source), Path(args.to)), indent=2))
    return 0


def _templates_removed_sheet(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.review import REMOVED_COLUMNS, _read_csv, removed_rows

    rows = removed_rows(_read_csv(Path(args.sheet)))
    _write_sheet(args.out, rows, REMOVED_COLUMNS)
    print(json.dumps({"removed_templates": len(rows), "rows": len({(r["property_id"], r["direction"]) for r in rows}),
                      "written": args.out}, indent=2))
    return 0


def _templates_merge_removed(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.review import _read_csv, merge_removed

    sheet = _read_csv(Path(args.sheet))
    rows, problems, restored = merge_removed(sheet, _read_csv(Path(args.removed)))
    if problems:
        print(json.dumps({"written": False, "problems": problems}, indent=2, ensure_ascii=False))
        return 1
    _write_sheet(args.sheet, rows, list(sheet[0].keys()))
    print(json.dumps({"written": True, "restored_templates": restored}, indent=2))
    return 0


def _templates_apply_review(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.review import apply_review

    result = apply_review(Path(args.bank), _read_instances(settings, args.usage_run),
                          Path(args.sheet) if args.sheet else None)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["written"] else 1


def _templates_coverage(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.review import reviewed_coverage
    from relief.template_checks import read_bank

    result = reviewed_coverage(read_bank(Path(args.bank)), _read_instances(settings, args.run_id))
    print(json.dumps(result, indent=2))
    return 0


def _stats(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.stats import seed_set_stats

    result = seed_set_stats(Path(settings.runs_dir) / args.run_id, Path(args.seeds), args.variant, args.minus)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _templates_review_sheet(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.db import pg_connect
    from relief.template_checks import acceptance, review_sheet
    from relief.templates import usage_from_run

    accepted = None
    if args.scores:
        with open(args.scores, encoding="utf-8") as f:
            accepted = acceptance([json.loads(line) for line in f], _read_instances(settings, args.usage_run), args.tau)
    with pg_connect(settings) as pg:
        summary = review_sheet(pg, Path(args.bank), usage_from_run(Path(settings.runs_dir) / args.usage_run),
                               args.coverage, accepted)
    print(json.dumps(summary, indent=2))
    return 0


def _infobox_stats_build(args, settings: Settings) -> int:
    from relief.infobox_stats import build

    print(json.dumps(build(settings, args.workers, args.pages_per_task, args.every, args.max_pages), indent=2))
    return 0


def _seeds_usage(args, settings: Settings) -> int:
    from collections import Counter
    from pathlib import Path

    from relief.candidates import KnowledgeBase
    from relief.db import neo4j_driver, pg_connect
    from relief.policy import INTERNAL_LABEL_PREFIXES, LIST_LIKE, WIKIMEDIA_INTERNAL
    from relief.seeds import SEED_SETS, read_seed_set, usage_roots, write_pilot

    seed_dir = Path(args.seed_dir)
    seed_sets = {name: read_seed_set(seed_dir / str(n) / f"{n}.csv") for n, name in SEED_SETS.items()}
    with pg_connect(settings) as pg, neo4j_driver(settings) as neo4j:
        kb = KnowledgeBase(pg, neo4j)
        with pg.cursor() as cursor:
            cursor.execute("SELECT DISTINCT wikidata_id FROM relief_titles WHERE is_article")
            articles = [row[0] for row in cursor.fetchall()]

        def classes_of(qids):
            classes = kb.classes(qids)
            internal = {c for c, (label, _) in kb.labels({c for cs in classes.values() for c in cs}).items()
                        if label and label.startswith(INTERNAL_LABEL_PREFIXES)}
            return {q: cs | ({"internal"} if cs & internal else set()) for q, cs in classes.items()}

        rows = usage_roots(seed_sets, articles, classes_of, args.random, args.seed,
                           frozenset(WIKIMEDIA_INTERNAL | LIST_LIKE | {"internal"}))
    write_pilot(rows, Path(args.out))
    print(json.dumps({"roots": len(rows), "articles_in_pool": len(articles),
                      "per_set": Counter(r["seed_set"] for r in rows), "out": args.out}, indent=2))
    return 0


def _seeds_from_titles(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.candidates import KnowledgeBase
    from relief.csvio import read_csv
    from relief.db import pg_connect
    from relief.seeds import from_titles, write_seeds

    titles = read_csv(args.titles)
    with pg_connect(settings) as pg:                                      # titles only need Postgres
        seeds, report = from_titles(titles, KnowledgeBase(pg, None).resolve_titles, args.seed_set)
    write_seeds(seeds, Path(args.out))
    print(json.dumps(report | {"out": args.out}, indent=2, ensure_ascii=False))
    return 0 if not report["unresolved"] else 1


def _seeds_check(args, settings: Settings) -> int:
    from pathlib import Path

    from relief import relations
    from relief.candidates import KnowledgeBase
    from relief.db import pg_connect
    from relief.seed_check import check, write_run
    from relief.template_checks import read_bank

    runs = Path(settings.runs_dir)
    with pg_connect(settings) as pg:
        kb = KnowledgeBase(pg, None)
        result, usable = check(runs / args.run_id, read_bank(Path(args.bank)), relations.load(pg, settings.runs_dir),
                               runs / args.reference if args.reference else None,
                               lambda qids: {q: label for q, (label, _) in kb.labels(qids).items()})
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.write_run:
        print(json.dumps(write_run(runs / args.run_id, runs / args.write_run, usable), indent=2))
    return 0


def _extract(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.align import read_seeds, run_extract
    from relief.candidates import KnowledgeBase
    from relief.db import neo4j_driver, pg_connect

    seeds = args.qids or read_seeds(Path(args.seeds))
    out_dir = Path(settings.runs_dir) / args.run_id
    with pg_connect(settings) as pg, neo4j_driver(settings) as neo4j:
        manifest = run_extract(KnowledgeBase(pg, neo4j), seeds, out_dir, settings.git_commit, args.max_edges or None)
    print(json.dumps(manifest, indent=2))
    print(f"written to {out_dir}")
    return 0


def _gold_sample(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.candidates import KnowledgeBase
    from relief.db import neo4j_driver, pg_connect
    from relief.gold import write_sheets

    run_dir = Path(settings.runs_dir) / args.run_id
    with open(run_dir / "instances.jsonl", encoding="utf-8") as f:
        instances = [json.loads(line) for line in f]
    with open(run_dir / "roots.jsonl", encoding="utf-8") as f:
        pages = {r["root"]: r.get("page_id") for r in map(json.loads, f)}
    qids = {i[k] for i in instances for k in ("root", "subject", "object")}
    with pg_connect(settings) as pg, neo4j_driver(settings) as neo4j:
        kb = KnowledgeBase(pg, neo4j)
        found = kb.labels(qids)
        labels = {q: l or q for q, (l, _) in found.items()}
        predicates = kb.predicate_labels({i["predicate"] for i in instances})
    summary = write_sheets(run_dir, instances, labels, predicates, pages, {q: d for q, (_, d) in found.items()},
                           args.n, args.overlap, args.calibration, args.minimum, args.seed)
    print(json.dumps(summary, indent=2))
    return 0


def _gold_second_round(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.gold import extend_overlap

    try:
        print(json.dumps(extend_overlap(Path(args.gold_dir), args.n), indent=2))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _gold_report(args, settings: Settings) -> int:
    from pathlib import Path

    from relief.gold import agreement_rounds, report

    if args.agreement_only:
        try:
            print(json.dumps(agreement_rounds(Path(args.gold_dir)), indent=2))
        except ValueError as error:                       # a typing error in a sheet, or a file that isn't UTF-8
            print(error, file=sys.stderr)
            return 1
        return 0
    if not args.instances and not args.run_id:
        print("gold report needs --run-id or --instances (or --agreement-only)", file=sys.stderr)
        return 2
    path = Path(args.instances) if args.instances else Path(settings.runs_dir) / args.run_id / "instances.jsonl"
    with open(path, encoding="utf-8") as f:
        instances = [json.loads(line) for line in f]
    try:
        result = report(Path(args.gold_dir), instances)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["written"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="relief", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="verify GPUs, Postgres and Neo4j from where RELIEF runs")
    check.add_argument("--only", nargs="+", choices=["runtime", "postgres", "neo4j"], help="run only these checks")
    check.add_argument("--json", action="store_true", help="print the results as JSON")
    check.set_defaults(handler=_check)

    titles = commands.add_parser("titles", help="clean title -> QID table (relief_titles); needed by everything else")
    titles_commands = titles.add_subparsers(dest="titles_command", required=True)
    titles_commands.add_parser("build", help="(re)build relief_titles").set_defaults(handler=_titles_build)

    anchors = commands.add_parser("anchors", help="anchor-text dictionary (relief_anchors table)")
    anchors_commands = anchors.add_subparsers(dest="anchors_command", required=True)
    anchors_build = anchors_commands.add_parser("build", help="count link texts over all articles (rebuilds the table)")
    anchors_build.add_argument("--workers", type=int, default=16)
    anchors_build.add_argument("--pages-per-task", type=int, default=20_000)
    anchors_build.add_argument("--max-pages", type=int, help="only the first N pages (smoke test)")
    anchors_build.add_argument("--aggregate-workers", type=int, default=0,
                               help="Postgres parallel workers for the final aggregation (needs shared memory)")
    anchors_build.add_argument("--aggregate-mem", default="256MB", help="Postgres work_mem for the aggregation")
    anchors_build.set_defaults(handler=_anchors_build)

    properties = commands.add_parser("properties", help="property statistics for the template bank (relief_properties)")
    properties_commands = properties.add_subparsers(dest="properties_command", required=True)
    properties_build = properties_commands.add_parser(
        "build", help="edge counts, metadata and symmetric/inverse shares of every HAS_TYPE property (one pass)")
    properties_build.add_argument("--sample", type=int, default=300, help="sampled edges per property")
    properties_build.add_argument("--workers", type=int, default=16, help="parallel scans of entityName ranges")
    properties_build.add_argument("--max-ranges", type=int, help="only the first N of the 1,000 ranges (smoke test)")
    properties_build.add_argument("--seed", type=int, default=2026)
    properties_build.set_defaults(handler=_properties_build)
    properties_relations = properties_commands.add_parser(
        "relations", help="inverse/symmetric properties for the R7 collapse: which source is used, or --fetch a snapshot")
    properties_relations.add_argument("--fetch", action="store_true", help="query Wikidata and write a new snapshot")
    properties_relations.add_argument("--out", help="snapshot file to write with --fetch")
    properties_relations.set_defaults(handler=_properties_relations)

    templates = commands.add_parser("templates", help="template bank for the NLI hypotheses")
    templates_commands = templates.add_subparsers(dest="templates_command", required=True)
    templates_generate = templates_commands.add_parser("generate", help="generate templates with the local LLM (GPU)")
    templates_generate.add_argument("--out", required=True, help="output folder, e.g. /runs/bank/smoke-20")
    templates_generate.add_argument("--properties", nargs="+", help="these property ids only")
    templates_generate.add_argument("--top", type=int, help="only the N most used properties")
    templates_generate.add_argument("--usage-run", help="extract run whose instances define usage (else edge counts)")
    templates_generate.add_argument("--batch-size", type=int, default=16)
    templates_generate.set_defaults(handler=_templates_generate)
    templates_check = templates_commands.add_parser("check", help="NLI direction and paraphrase-agreement checks")
    templates_check.add_argument("--bank", required=True, help="bank folder from `templates generate`")
    templates_check.add_argument("--usage-run", help="extract run for the agreement check on real evidence")
    templates_check.set_defaults(handler=_templates_check)
    templates_review = templates_commands.add_parser("review-sheet", help="usage-weighted review sheet (CSV)")
    templates_review.add_argument("--bank", required=True)
    templates_review.add_argument("--usage-run", required=True)
    templates_review.add_argument("--coverage", type=float, default=0.99)
    templates_review.set_defaults(handler=_templates_review_sheet)
    templates_review.add_argument("--scores", help="pairs.jsonl of the run: adds reviewed rows that accept almost "
                                                   "nothing or everything, and writes acceptance.csv (not for annotators)")
    templates_review.add_argument("--tau", type=float, default=0.63, help="threshold for --scores")
    templates_new = templates_commands.add_parser(
        "new-version", help="copy a bank before a top-up review; the old version is never changed")
    templates_new.add_argument("--from", dest="source", required=True, help="e.g. /runs/bank/full-v1")
    templates_new.add_argument("--to", required=True, help="e.g. /runs/bank/full-v2")
    templates_new.set_defaults(handler=_templates_new_version)
    templates_removed = templates_commands.add_parser(
        "removed-sheet", help="top-up sheet: the generated templates a review removed, for keep/drop")
    templates_removed.add_argument("--sheet", required=True, help="reviewed review_sheet.csv")
    templates_removed.add_argument("--out", required=True, help="removed_review.csv to write")
    templates_removed.set_defaults(handler=_templates_removed_sheet)
    templates_merge = templates_commands.add_parser(
        "merge-removed", help="put the templates marked keep back into review_sheet.csv (then run apply-review)")
    templates_merge.add_argument("--sheet", required=True, help="review_sheet.csv, updated in place")
    templates_merge.add_argument("--removed", required=True, help="the decided removed_review.csv")
    templates_merge.set_defaults(handler=_templates_merge_removed)
    templates_apply = templates_commands.add_parser(
        "apply-review", help="read the decisions of review_sheet.csv into the bank")
    templates_apply.add_argument("--bank", required=True)
    templates_apply.add_argument("--usage-run", required=True, help="for the reviewed coverage")
    templates_apply.add_argument("--sheet", help="the filled-in sheet, if it isn't <bank>/review_sheet.csv (folders made "
                                                 "by the container belong to root)")
    templates_apply.set_defaults(handler=_templates_apply_review)
    templates_coverage = templates_commands.add_parser(
        "coverage", help="reviewed-template share of a run's instances, and the most used unreviewed rows")
    templates_coverage.add_argument("--bank", required=True)
    templates_coverage.add_argument("--run-id", required=True)
    templates_coverage.set_defaults(handler=_templates_coverage)

    stats = commands.add_parser("stats", help="RELIEF summaries vs the original SUMMARY edges, per root and seed set")
    stats.add_argument("--run-id", required=True, help="a summarised run")
    stats.add_argument("--seeds", default="seeds/wikies_seeds.csv", help="CSV with qid and seed_sets columns")
    stats.add_argument("--variant", type=_variant, help="a `summarise --variant` folder")
    stats.add_argument("--minus", type=_variant, help="another variant of the run: facts kept, gone and new against it")
    stats.set_defaults(handler=_stats)

    infobox = commands.add_parser("infobox-stats", help="infobox field statistic (diagnostic; relief_infobox_* tables)")
    infobox_commands = infobox.add_subparsers(dest="infobox_command", required=True)
    infobox_build = infobox_commands.add_parser("build", help="field links vs Wikidata edges over the articles")
    infobox_build.add_argument("--workers", type=int, default=16)
    infobox_build.add_argument("--pages-per-task", type=int, default=20_000)
    infobox_build.add_argument("--every", type=int, default=1, help="only pages whose id is divisible by N (sample)")
    infobox_build.add_argument("--max-pages", type=int, help="only the first N pages (smoke test)")
    infobox_build.set_defaults(handler=_infobox_stats_build)

    seeds = commands.add_parser("seeds", help="root lists")
    seeds_commands = seeds.add_subparsers(dest="seeds_command", required=True)
    seeds_usage = seeds_commands.add_parser(
        "usage", help="all WikES seeds + random articles: the roots whose instances weight the template review")
    seeds_usage.add_argument("--seed-dir", required=True,
                             help="wiki-entity-summarization/data/seed_nodes (holds 1/1.csv ... 4/4.csv)")
    seeds_usage.add_argument("--random", type=int, default=1000, help="random non-seed articles")
    seeds_usage.add_argument("--seed", type=int, default=2026)
    seeds_usage.add_argument("--out", default="pilot/usage_roots.csv")
    seeds_usage.set_defaults(handler=_seeds_usage)

    seeds_titles = seeds_commands.add_parser("from-titles", help="seed file from a list of Wikipedia titles")
    seeds_titles.add_argument("--titles", required=True, help="CSV with title, and optionally category and qid "
                                                              "(a qid is used as given, for titles the lookup can't find)")
    seeds_titles.add_argument("--seed-set", required=True, help="name of the seed set, e.g. Vital3")
    seeds_titles.add_argument("--out", required=True)
    seeds_titles.set_defaults(handler=_seeds_from_titles)
    seeds_check = seeds_commands.add_parser(
        "check", help="levels 1 and 2 of a new seed set: enough facts, reviewed templates (after `extract`)")
    seeds_check.add_argument("--run-id", required=True)
    seeds_check.add_argument("--bank", required=True)
    seeds_check.add_argument("--reference", default="seeds-v1",
                             help="run to compare infobox fields and classes with; empty string: no comparison")
    seeds_check.add_argument("--write-run", help="copy the roots that can reach 10 facts to this new run id")
    seeds_check.set_defaults(handler=_seeds_check)

    score = commands.add_parser("score", help="R5-R6: NLI scores for every instance of an extract run (GPU)")
    score.add_argument("--run-id", required=True, help="extract run under the runs directory")
    score.add_argument("--bank", required=True, help="reviewed template bank folder (bank.tsv)")
    score.add_argument("--baseline-bank", help="bank folder before review, for the generated-templates comparison")
    score.add_argument("--model", choices=["roberta", "deberta"], default="roberta")
    summarise = commands.add_parser("summarise", help="R7-R8: decide and store the ground truth of a scored run")
    summarise.add_argument("--run-id", required=True)
    summarise.add_argument("--bank", required=True, help="bank folder the run was scored with (template ids)")
    summarise.add_argument("--model", choices=["roberta", "deberta"], default="roberta")
    summarise.add_argument("--tau", type=_share, required=True,
                           help="threshold of this seed set: 0.63 for the WikES seeds, else from `relief evaluate`")
    summarise.add_argument("--variant", type=_variant, help="write only to <run>/summaries/<NAME>/, to compare settings")
    summarise.add_argument("--aggregation", choices=["mean", "max"], default="mean")
    summarise.add_argument("--templates", choices=["reviewed", "reviewed_present", "generated", "generic"], default="reviewed",
                           help="reviewed_present: without the past-tense templates the review added; generated and "
                                "reviewed_present need a run scored with --baseline-bank")
    summarise.add_argument("--no-db", action="store_true",
                           help="only write <run>/summaries/, not the tables; which properties are inverse or symmetric is still "
                                "read from the database")
    summarise.set_defaults(handler=_summarise)
    score.add_argument("--batch-size", type=int, default=64)
    score.add_argument("--dtype", choices=["float32", "float16"], default="float32",
                       help="float32 (default) gives the same scores on any GPU; float16 output goes to scores/<model>-float16_<bank>")
    score.set_defaults(handler=_score)

    evaluation = commands.add_parser("evaluate", help="R7 on the gold set: τ and settings on dev, figures on test")
    evaluation.add_argument("--gold-dir", required=True, help="folder with key.csv and gold_labels.csv")
    evaluation.add_argument("--instances", required=True, help="instances.jsonl of the scored run (stratum sizes)")
    evaluation.add_argument("--scores", required=True, action="append", help="pairs.jsonl of `relief score`; repeatable")
    evaluation.add_argument("--out", required=True, help="folder for settings.csv, summary.json; one per call")
    evaluation.add_argument("--tau", type=_share, action="append", default=[], help="also test this fixed τ; repeatable")
    evaluation.add_argument("--precision-target", type=_share, default=0.90)
    evaluation.add_argument("--min-recall", type=_share, default=0.50,
                            help="a τ with less recall doesn't count as reaching the target")
    evaluation.add_argument("--final", action="store_true",
                            help="open the test part (40%%); do this once, when everything is decided")
    evaluation.add_argument("--setting", default="reviewed/mean/none", metavar="TEMPLATES/AGGREGATION/GUARD",
                            choices=[f"{t}/{a}/{g}" for t in ("reviewed", "reviewed_present", "generated", "generic")
                                     for a in ("mean", "max") for g in ("none", "0.5")],
                            help="for the detailed files, if another setting won on dev, e.g. reviewed/max/none; --tau always "
                                 "tests reviewed/mean/none")
    evaluation.add_argument("--seeds", help="seed file with categories, for the results by topic")
    evaluation.add_argument("--stability", action="store_true",
                            help="also: how often the winning setting wins in resamples, and how it does on items it wasn't chosen on")
    evaluation.set_defaults(handler=_evaluate)

    comparison = commands.add_parser("compare", help="chosen settings on the same labels: figures with intervals, differences, "
                                                     "groups, relations, single templates, errors")
    comparison.add_argument("--gold-dir", required=True, help="folder with key.csv, gold_labels.csv and the annotators' sheets")
    comparison.add_argument("--instances", required=True, help="instances.jsonl of the run the sample was drawn from")
    comparison.add_argument("--system", required=True, action="append", metavar="NAME=PAIRS@TAU[@SETTING]",
                            help="a scored setting, e.g. A=<run>/scores/roberta_full-v1/pairs.jsonl@0.63 or "
                                 "C=<run>/scores/deberta_full-v2/pairs.jsonl@0.99215@reviewed_present/mean/none; repeatable, "
                                 "each one is compared with those before it")
    comparison.add_argument("--out", required=True, help="folder for systems.csv, differences.csv, groups.csv, ...; one per call")
    comparison.add_argument("--seeds", help="seed file with categories, for the results by topic")
    comparison.add_argument("--bank", action="append", default=[], help="bank.tsv: results by reviewed or not; a second one, the "
                                                                        "newer version: also by changed or kept")
    comparison.add_argument("--reference", help="instances.jsonl of the seed set the setting was made for: results by whether a "
                                                "relation occurs there")
    comparison.add_argument("--borderline-word", default="borderline", help="an item counts as borderline if a note has this word")
    comparison.add_argument("--final", action="store_true",
                            help="open the test part (40%%); do this once, when everything is decided")
    comparison.set_defaults(handler=_compare)

    extract = commands.add_parser("extract", help="R1-R4: candidate instances (edge x evidence) for a list of roots")
    extract.add_argument("--seeds", default="pilot/pilot_seeds.csv", help="CSV with a `qid` column")
    extract.add_argument("--qids", nargs="+", help="roots given directly, instead of --seeds")
    extract.add_argument("--run-id", required=True, help="output folder name under the runs directory")
    extract.add_argument("--max-edges", type=int, default=1_000_000,
                         help="skip (and list) roots with more edges: a limit on time and memory; 0: no limit")
    extract.set_defaults(handler=_extract)

    gold = commands.add_parser("gold", help="gold-set annotation sheets")
    gold_commands = gold.add_subparsers(dest="gold_command", required=True)
    gold_sample = gold_commands.add_parser("sample", help="stratified sheets from an extract run")
    gold_sample.add_argument("--run-id", required=True)
    gold_sample.add_argument("--n", type=int, default=1000, help="main sample size (without calibration)")
    gold_sample.add_argument("--overlap", type=int, default=300, help="items both annotators label")
    gold_sample.add_argument("--calibration", type=int, default=30)
    gold_sample.add_argument("--minimum", type=int, default=30, help="minimum items per stratum")
    gold_sample.add_argument("--seed", type=int, default=2026)
    gold_sample.set_defaults(handler=_gold_sample)
    gold_round = gold_commands.add_parser(
        "second-round", help="after new labelling rules: put fresh split items into both sheets for a new agreement check")
    gold_round.add_argument("--gold-dir", required=True)
    gold_round.add_argument("--n", type=int, default=150)
    gold_round.set_defaults(handler=_gold_second_round)
    gold_report = gold_commands.add_parser(
        "report", help="final labels (gold_labels.csv), agreement and Phase 1 figures after labelling")
    gold_report.add_argument("--gold-dir", required=True, help="folder with key.csv and the labelled sheets")
    gold_report.add_argument("--agreement-only", action="store_true",
                             help="only the agreement of the two annotators, e.g. after the overlap")
    source = gold_report.add_mutually_exclusive_group()
    source.add_argument("--run-id", help="extract run whose instances give the stratum sizes")
    source.add_argument("--instances", help="instances.jsonl path, instead of --run-id")
    gold_report.set_defaults(handler=_gold_report)
    gold_count = gold_commands.add_parser(
        "label-count", help="how many labels are enough to choose τ (uses all labels: only after the final comparison)")
    gold_count.add_argument("--gold-dir", required=True, help="folder with key.csv and gold_labels.csv")
    gold_count.add_argument("--instances", required=True, help="instances.jsonl of the scored run")
    gold_count.add_argument("--scores", required=True, help="pairs.jsonl of `relief score`")
    gold_count.add_argument("--sizes", type=_positive, nargs="+", default=[330, 600, 1030], help="numbers of labels to try")
    gold_count.add_argument("--draws", type=_positive, default=300, help="random samples per number of labels")
    gold_count.add_argument("--precision-target", type=_share, default=0.90)
    gold_count.add_argument("--min-recall", type=_share, default=0.50)
    gold_count.add_argument("--templates", choices=["reviewed", "reviewed_present", "generated", "generic"], default="reviewed")
    gold_count.add_argument("--aggregation", choices=["mean", "max"], default="mean")
    gold_count.set_defaults(handler=_gold_label_count)
    return parser


def main(argv=None) -> int:
    try:
        from dotenv import find_dotenv, load_dotenv

        # outside Docker: pick up the preprocessor's .env; real environment variables still win
        load_dotenv(find_dotenv(usecwd=True), override=False)
    except ImportError:
        pass
    for stream in (sys.stdout, sys.stderr):                               # piped on Windows they can't write "τ" otherwise
        if (stream.encoding or "").lower().replace("-", "") != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args, Settings.from_env())
    except (ValueError, OSError) as error:
        # these commands read files people make and name by hand; RELIEF_TRACEBACK=1 shows where an error comes from
        if args.handler not in (_evaluate, _compare, _gold_label_count, _summarise, _stats) or os.environ.get("RELIEF_TRACEBACK"):
            raise
        print(f"relief {args.command}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
