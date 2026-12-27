"""R7 decision and R8 storage: the RELIEF ground truth of a scored run.

    relief summarise --run-id RUN --bank /runs/bank/<name> --tau 0.63
                    [--model roberta] [--aggregation mean] [--templates reviewed] [--variant NAME]

Decision (ground-truth policy §7, setting of 2026-12-08): an evidence's score is the mean P(entailment) over the
reviewed templates of its (property, direction) row; an edge is accepted when its best evidence reaches tau (no
contradiction guard). Of two accepted edges that state one fact (inverse properties, or one symmetric property in both
directions, see relations.py) only the one with the root as subject is kept; the other is named in `collapsed_from`.
`best_per_pair` marks, per (root, neighbour), the accepted edge with the highest score (2023 comparison variant).

--tau has no default: the τ belongs to a seed set, not to RELIEF (plan, Phase 7). --variant writes to
<run>/summaries/<NAME>/ only, to compare settings of one run without touching its ground truth or the database.

Written (a re-run of the same run id replaces its rows):
    <run>/summaries/summaries.tsv, manifest.json
    <run>/summaries/acceptance.csv                               instances and accepted instances per relation (no labels needed;
                                                                 `relief stats` warns about relations that lose or pass everything)
    relief_runs(run_id, ...)                                     setting, versions, counts, relations source
    relief_nli(run_id, root, s, p, o, unit, template_id, ...)    every (evidence, template) probability
    relief_evidence(run_id, root, s, p, o, unit, ...)            every evidence, accepted or not, with its score
    relief_summaries(run_id, root, s, p, o, score, ...)          the ground truth
Together they let the ground truth be recomputed for any tau without re-running NLI (policy §9).
"""
from __future__ import annotations

import csv
import io
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import relief
from relief.anchors import _tsv
from relief.csvio import read_jsonl
from relief.evaluate import check_template_set, decide, is_past, key_of, reaches, read_pairs
from relief.scoring import MODELS, find_scores
from relief.template_checks import read_bank

POLICY = {"model": "roberta", "templates": "reviewed", "aggregation": "mean", "tau": 0.63, "guard": None}

SUMMARY_COLUMNS = ["root", "subject", "predicate", "object", "score", "unit", "evidence_type", "evidence", "mention",
                   "mention_source", "mention_rule", "template_id", "collapsed_from", "best_per_pair"]

DDL = [
    """CREATE TABLE IF NOT EXISTS relief_runs (run_id text PRIMARY KEY, created_at timestamptz, git_commit text,
        relief_version text, model text, revision text, dtype text, templates text, aggregation text, tau real,
        guard real, bank text, bank_review jsonb, relations_source text, instances integer, evidence integer,
        accepted_evidence integer, accepted_edges integer, summaries integer, manifest jsonb)""",
    """CREATE TABLE IF NOT EXISTS relief_nli (run_id text, root text, s text, p text, o text, unit text,
        template_id text, template_sets text, p_entail real, p_neutral real, p_contra real)""",
    """CREATE TABLE IF NOT EXISTS relief_evidence (run_id text, root text, s text, p text, o text, unit text,
        evidence_type text, evidence text, context text, mention text, mention_source text, mention_rule text,
        naming boolean, templates integer, score real, p_contra real, accepted boolean)""",
    """CREATE TABLE IF NOT EXISTS relief_summaries (run_id text, root text, s text, p text, o text, score real,
        unit text, evidence_type text, evidence text, mention text, mention_source text, mention_rule text,
        template_id text, collapsed_from text, best_per_pair boolean)""",
    "CREATE INDEX IF NOT EXISTS relief_summaries_run_root ON relief_summaries (run_id, root)",
    "CREATE INDEX IF NOT EXISTS relief_evidence_run_root ON relief_evidence (run_id, root)",
    "CREATE INDEX IF NOT EXISTS relief_nli_run_root ON relief_nli (run_id, root)",
]


_key = key_of


def template_ids(bank_rows: list[dict]) -> dict:
    """(property, direction, template) -> template id; reviewed rows win over generated ones with the same text."""
    out = {}
    order = {"generic": 0, "generated": 1, "reviewed": 2}
    for r in sorted(bank_rows, key=lambda r: order.get(r["source"], 0)):
        directions = ("forward", "inverse") if r["source"] == "generic" else (r["direction"],)
        for d in directions:
            out[(r["property_id"], d, r["template"])] = r["template_id"]
    return out


def rows_of_set(rows: list[dict], templates: str) -> list[dict]:
    """The scored templates of one evidence that belong to a set. `reviewed_present` = reviewed without the past-tense
    templates that the review added (as in evaluate.py); without any left, the generic sentence."""
    if templates != "reviewed_present":
        return [p for p in rows if templates in p["sets"]]
    generated = {p["template"] for p in rows if "generated" in p["sets"]}
    present = [p for p in rows if "reviewed" in p["sets"] and not (is_past(p["template"]) and p["template"] not in generated)]
    return present or [p for p in rows if "generic" in p["sets"]]


def decide_evidence(instances: list[dict], pairs: list[dict], ids: dict, templates: str, aggregation: str,
                    tau: float) -> list[dict]:
    """One row per unique evidence (instance key), with its score and whether it reaches tau."""
    grouped = defaultdict(list)
    for p in pairs:
        grouped[_key(p)].append(p)
    scored = {k: chosen for k, rows in grouped.items() if (chosen := rows_of_set(rows, templates))}
    out, seen = [], set()
    for inst in instances:
        key = _key(inst)
        if key in seen or key not in scored:
            continue
        seen.add(key)
        rows = scored[key]
        value, _ = decide([(r["p_entail"], r["p_contra"], r["template"]) for r in rows], aggregation, None)
        best = max(rows, key=lambda r: r["p_entail"])
        direction = "forward" if inst["root_is_subject"] else "inverse"
        out.append({**inst, "unit": key[4], "templates": len(rows), "score": value,
                    "p_contra": sum(r["p_contra"] for r in rows) / len(rows), "accepted": reaches(value, tau),
                    "template_id": ids.get((inst["predicate"], direction, best["template"]), "")})
    return out


def acceptance(instances: list[dict], evidence: list[dict]) -> list[dict]:
    """Per relation and direction: instances of the run and how many are accepted, the most used relations first."""
    accepted = {_key(e) for e in evidence if e["accepted"]}
    total, taken = Counter(), Counter()
    for i in instances:
        relation = i["predicate"], "forward" if i["root_is_subject"] else "inverse"
        total[relation] += 1
        taken[relation] += _key(i) in accepted
    return [{"property_id": p, "direction": d, "instances": n, "accepted": taken[(p, d)], "share": round(taken[(p, d)] / n, 4)}
            for (p, d), n in sorted(total.items(), key=lambda x: (-x[1], x[0]))]


def edges(evidence: list[dict]) -> list[dict]:
    """Accepted edges, each with its best evidence."""
    best = {}
    for e in evidence:
        if not e["accepted"]:
            continue
        key = e["root"], e["subject"], e["predicate"], e["object"]
        if key not in best or e["score"] > best[key]["score"]:
            best[key] = e
    return [dict(e, collapsed_from="", best_per_pair=False) for _, e in sorted(best.items())]


def collapse(accepted: list[dict], relations) -> list[dict]:
    """Drop (n, q, root) when (root, p, n) is accepted and states the same fact; mark the best edge per pair."""
    forward = defaultdict(list)                                    # (root, neighbour) -> edges with root as subject
    for e in accepted:
        if e["subject"] == e["root"] and e["object"] != e["root"]:
            forward[(e["root"], e["object"])].append(e)
    kept = []
    for e in accepted:
        if e["object"] == e["root"] and e["subject"] != e["root"]:
            twin = next((f for f in sorted(forward[(e["root"], e["subject"])], key=lambda f: f["predicate"])
                         if relations.same_fact(f["predicate"], e["predicate"])), None)
            if twin is not None:
                twin["collapsed_from"] = " ".join(filter(None, [twin["collapsed_from"],
                                                                f"{e['subject']}|{e['predicate']}|{e['object']}"]))
                continue
        kept.append(e)
    per_pair = defaultdict(list)
    for e in kept:
        neighbour = e["object"] if e["subject"] == e["root"] else e["subject"]
        per_pair[(e["root"], neighbour)].append(e)
    for group in per_pair.values():
        max(group, key=lambda e: (e["score"], -int(e["predicate"][1:])))["best_per_pair"] = True
    return kept


def _copy(cursor, table: str, columns: list[str], rows) -> None:
    buffer = io.StringIO()
    for row in rows:
        buffer.write("\t".join("\\N" if v is None else _tsv(str(v)) for v in row) + "\n")
    buffer.seek(0)
    cursor.copy_expert(f"COPY {table} ({', '.join(columns)}) FROM STDIN", buffer)


def store(pg, run_id: str, run_row: dict, pairs: list[dict], pair_ids: list[str], evidence: list[dict],
          summaries: list[dict]) -> None:
    with pg.cursor() as cursor:
        for statement in DDL:
            cursor.execute(statement)
        for table in ("relief_runs", "relief_nli", "relief_evidence", "relief_summaries"):
            cursor.execute(f"DELETE FROM {table} WHERE run_id = %s", (run_id,))
        columns = list(run_row)
        cursor.execute(f"INSERT INTO relief_runs ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
                       [json.dumps(v) if isinstance(v, dict) else v for v in run_row.values()])
        _copy(cursor, "relief_nli", ["run_id", "root", "s", "p", "o", "unit", "template_id", "template_sets",
                                     "p_entail", "p_neutral", "p_contra"],
              ((run_id, *_key(p), tid, ",".join(p["sets"]), p["p_entail"], p["p_neutral"], p["p_contra"])
               for p, tid in zip(pairs, pair_ids)))
        _copy(cursor, "relief_evidence", ["run_id", "root", "s", "p", "o", "unit", "evidence_type", "evidence",
                                          "context", "mention", "mention_source", "mention_rule", "naming",
                                          "templates", "score", "p_contra", "accepted"],
              ((run_id, e["root"], e["subject"], e["predicate"], e["object"], e["unit"], e["evidence_type"],
                e["evidence"], e.get("context", ""), e["mention"], e["mention_source"], e["mention_rule"],
                e["naming"], e["templates"], round(e["score"], 6), round(e["p_contra"], 6), e["accepted"])
               for e in evidence))
        _copy(cursor, "relief_summaries", ["run_id", "root", "s", "p", "o", "score", "unit", "evidence_type",
                                           "evidence", "mention", "mention_source", "mention_rule", "template_id",
                                           "collapsed_from", "best_per_pair"],
              ((run_id, e["root"], e["subject"], e["predicate"], e["object"], round(e["score"], 6), e["unit"],
                e["evidence_type"], e["evidence"], e["mention"], e["mention_source"], e["mention_rule"],
                e["template_id"], e["collapsed_from"], e["best_per_pair"]) for e in summaries))
    pg.commit()


def summarise(pg, run_dir: Path, bank: Path, relations, git_commit: str, model: str = POLICY["model"],
              tau: float = POLICY["tau"], aggregation: str = POLICY["aggregation"],
              templates: str = POLICY["templates"], write_db: bool = True, variant: str | None = None) -> dict:
    instances = read_jsonl(run_dir / "instances.jsonl", ("root", "subject", "predicate", "object", "unit", "root_is_subject"))
    scores = find_scores(run_dir, model, bank)
    pairs = read_pairs(scores / "pairs.jsonl")
    score_manifest = json.loads((scores / "manifest.json").read_text(encoding="utf-8"))
    bank_rows = read_bank(bank)
    ids = template_ids(bank_rows)
    direction = {_key(i): "forward" if i["root_is_subject"] else "inverse" for i in instances}
    pair_ids = [ids.get((p["predicate"], direction.get(_key(p), "forward"), p["template"]), "") for p in pairs]

    check_template_set(templates, pairs, scores)
    evidence = decide_evidence(instances, pairs, ids, templates, aggregation, tau)
    if not evidence:                                            # before anything is written: it would replace the run's ground truth
        raise ValueError(f"{scores}: no instance of {run_dir.name} has scores; were they made for another run?")
    accepted = edges(evidence)
    summaries = collapse(accepted, relations)

    out = run_dir / "summaries" / variant if variant else run_dir / "summaries"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "summaries.tsv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows({**e, "score": round(e["score"], 6), "evidence": _tsv(e["evidence"])} for e in summaries)
    with open(out / "acceptance.csv", "w", encoding="utf-8", newline="") as f:
        rows = acceptance(instances, evidence)
        writer = csv.DictWriter(f, fieldnames=["property_id", "direction", "instances", "accepted", "share"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    bank_manifest = bank / "manifest.json"
    review = json.loads(bank_manifest.read_text(encoding="utf-8")).get("review") if bank_manifest.exists() else None
    run_row = {"run_id": run_dir.name, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "git_commit": git_commit, "relief_version": relief.__version__, "model": MODELS[model][0],
               "revision": MODELS[model][1], "dtype": score_manifest.get("dtype", "float16"), "templates": templates,
               "aggregation": aggregation, "tau": tau, "guard": None, "bank": str(bank), "bank_review": review,
               "relations_source": relations.source, "instances": len(instances), "evidence": len(evidence),
               "accepted_evidence": sum(e["accepted"] for e in evidence), "accepted_edges": len(accepted),
               "summaries": len(summaries)}
    manifest = {**run_row, "variant": variant, "collapsed": len(accepted) - len(summaries),
                "best_per_pair": sum(e["best_per_pair"] for e in summaries),
                "roots": len({e["root"] for e in instances}),
                "roots_with_summaries": len({e["root"] for e in summaries}), "scores": score_manifest}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if write_db and not variant:
        store(pg, run_dir.name, run_row, pairs, pair_ids, evidence, summaries)
    return {k: v for k, v in manifest.items() if k != "scores"}
