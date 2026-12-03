"""Human review of the template bank and the infobox phrasings (A8): sheets out, decisions back in.

    relief templates phrasings-sheet --bank /runs/bank/<name> --usage-run RUN    -> phrasings_review.csv
    relief templates apply-review --bank /runs/bank/<name> --usage-run RUN       <- review_sheet.csv, phrasings_review.csv

Decisions (one per row; an empty decision means "not reviewed yet"):
    templates   ok        the usable templates are right as they are
                fix       use exactly the templates in corrected_templates (" | "-separated, {subject}/{object})
                generic   use only the generic sentence
    phrasings   ok        the phrasing is right
                fix       use corrected_phrasing ({root}/{value})
                literal   keep the literal premise "{root}'s {field}: {value}."
apply-review writes the decisions into bank.tsv / phrasings.tsv (reviewed = True) and the reviewed coverage (share of the
usage run's instances whose template or field was reviewed) into manifest.json. A row with an invalid decision or an
invalid corrected template stops the import and is reported; nothing is written then.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from relief.phrasings import COLUMNS as PHRASING_COLUMNS, field_examples, phrasing_issue
from relief.template_checks import CHECK_COLUMNS, read_bank
from relief.templates import BANK_COLUMNS, format_issue

TEMPLATE_DECISIONS = {"ok", "fix", "generic"}
PHRASING_DECISIONS = {"ok", "fix", "literal"}
PHRASING_SHEET = ["template", "field", "raw_field", "instances", "top_share", "phrasing", "format_issue", "examples",
                  "decision", "corrected_phrasing", "note"]


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:          # Excel saves with or without a BOM
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]


def _write_tsv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def phrasings_sheet(bank: Path, instances: list[dict]) -> dict:
    with open(bank / "phrasings.tsv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    examples, _, _ = field_examples(instances)
    out = [{"template": r["template"], "field": r["field"], "raw_field": r["raw_field"], "instances": r["instances"],
            "top_share": r["top_share"], "phrasing": r["phrasing"], "format_issue": r["format_issue"],
            "examples": " ; ".join(examples.get((r["template"], r["field"]), [])[:3]),
            "decision": "", "corrected_phrasing": "", "note": ""}
           for r in sorted(rows, key=lambda r: -int(r["instances"]))]
    with open(bank / "phrasings_review.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=PHRASING_SHEET)
        writer.writeheader()
        writer.writerows(out)
    return {"rows": len(out), "instances": sum(int(r["instances"]) for r in out)}


def apply_template_review(bank_rows: list[dict], sheet: list[dict]) -> tuple[list[dict], list[str], set]:
    """New bank rows, problems found, reviewed (property, direction) keys."""
    problems, decided = [], {}
    for n, row in enumerate(sheet, 2):                                  # line 1 is the header
        decision = row.get("decision", "").lower()
        if not decision:
            continue
        key = (row["property_id"], row["direction"])
        if decision not in TEMPLATE_DECISIONS:
            problems.append(f"review_sheet.csv line {n} ({key[0]} {key[1]}): unknown decision {decision!r}")
            continue
        corrected = [t.strip() for t in row.get("corrected_templates", "").split("|") if t.strip()]
        if decision == "fix":
            if not corrected:
                problems.append(f"review_sheet.csv line {n} ({key[0]} {key[1]}): 'fix' without corrected_templates")
            for t in corrected:
                issue = format_issue(t, key[1])
                if issue:
                    problems.append(f"review_sheet.csv line {n} ({key[0]} {key[1]}): {t!r} fails the format check "
                                    f"({issue})")
        decided[key] = (decision, corrected)
    out = []
    for row in bank_rows:
        if row["source"] == "reviewed" and (row["property_id"], row["direction"]) in decided:
            continue                                                    # replaced by this import
        key = (row["property_id"], row["direction"])
        if row["source"] == "generated" and key in decided:
            decision = decided[key][0]
            row = {**row, "reviewed": True}
            if decision in ("fix", "generic"):
                row["usable"] = False
        out.append(row)
    for (pid, direction), (decision, corrected) in decided.items():
        for rank, t in enumerate(corrected if decision == "fix" else [], 1):
            out.append({"template_id": f"{pid}:{direction}:r{rank}", "property_id": pid, "direction": direction,
                        "rank": rank, "template": t, "source": "reviewed", "format_ok": True, "format_issue": "",
                        "reviewed": True, "usable": True})
    return out, problems, set(decided)


def apply_phrasing_review(phrasings: list[dict], sheet: list[dict]) -> tuple[list[dict], list[str], set]:
    problems, decided = [], {}
    for n, row in enumerate(sheet, 2):
        decision = row.get("decision", "").lower()
        if not decision:
            continue
        key = (row["template"], row["field"])
        if decision not in PHRASING_DECISIONS:
            problems.append(f"phrasings_review.csv line {n} ({key[0]} | {key[1]}): unknown decision {decision!r}")
            continue
        corrected = row.get("corrected_phrasing", "")
        if decision == "fix" and (not corrected or phrasing_issue(corrected)):
            problems.append(f"phrasings_review.csv line {n} ({key[0]} | {key[1]}): corrected_phrasing {corrected!r} "
                            f"fails the format check ({phrasing_issue(corrected) if corrected else 'empty'})")
        decided[key] = (decision, corrected)
    out = []
    for row in phrasings:
        key = (row["template"], row["field"])
        if key in decided:
            decision, corrected = decided[key]
            row = {**row, "reviewed": True, "decision": decision}
            if decision == "fix":
                row["phrasing"], row["format_ok"], row["format_issue"] = corrected, True, ""
        out.append(row)
    return out, problems, set(decided)


def apply_review(bank: Path, instances: list[dict]) -> dict:
    usage = Counter((i["predicate"], "forward" if i["root_is_subject"] else "inverse") for i in instances)
    _, field_counts, _ = field_examples(instances)
    summary, problems, writes = {}, [], []
    if (bank / "review_sheet.csv").exists():
        rows, found, keys = apply_template_review(read_bank(bank), _read_csv(bank / "review_sheet.csv"))
        problems += found
        writes.append((bank / "bank.tsv", rows, BANK_COLUMNS + CHECK_COLUMNS))
        summary["templates"] = {"reviewed_directions": len(keys),
                                "reviewed_coverage": round(sum(usage[k] for k in keys) / (sum(usage.values()) or 1), 4)}
    if (bank / "phrasings_review.csv").exists():
        with open(bank / "phrasings.tsv", encoding="utf-8", newline="") as f:
            phrasings = list(csv.DictReader(f, delimiter="\t"))
        rows, found, keys = apply_phrasing_review(phrasings, _read_csv(bank / "phrasings_review.csv"))
        problems += found
        writes.append((bank / "phrasings.tsv", rows, PHRASING_COLUMNS + ["decision"]))
        reworded = sum(field_counts[(r["template"], r["field"])] for r in phrasings)
        summary["phrasings"] = {"reviewed_fields": len(keys),
                                "reviewed_coverage": round(sum(field_counts[k] for k in keys) / (reworded or 1), 4)}
    if problems:
        return {"written": False, "problems": problems}
    for path, rows, columns in writes:
        _write_tsv(path, rows, columns)
    manifest_path = bank / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["review"] = summary
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"written": True, **summary}
