"""Human review of the template bank (A8): decisions from review_sheet.csv back into the bank.

    relief templates apply-review --bank /runs/bank/<name> --usage-run RUN       <- <bank>/review_sheet.csv

Decisions (one per row; an empty decision means "not reviewed yet"), see docs/template-review-guidelines.md:
    ok        the usable templates are right as they are
    fix       use exactly the templates in corrected_templates (" | "-separated, {subject}/{object})
    generic   use only the generic sentence
apply-review writes the decisions into bank.tsv (reviewed = True) and the reviewed coverage (share of the usage run's
instances whose (property, direction) was reviewed) into manifest.json. A row with an invalid decision or an invalid
corrected template stops the import and is reported; nothing is written then.

Infobox premises stay literal ("{root}'s {field}: {value}."; decision 2026-12-04), so there is nothing to review there.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from relief.template_checks import CHECK_COLUMNS, read_bank
from relief.templates import BANK_COLUMNS, format_issue

TEMPLATE_DECISIONS = {"ok", "fix", "generic"}


def _read_csv(path: Path) -> list[dict]:
    """Excel saves with or without a BOM, and with ';' instead of ',' under some regional settings."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        f.seek(0)
        delimiter = ";" if header.count(";") > header.count(",") else ","
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k}
                for row in csv.DictReader(f, delimiter=delimiter)]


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


def apply_review(bank: Path, instances: list[dict]) -> dict:
    usage = Counter((i["predicate"], "forward" if i["root_is_subject"] else "inverse") for i in instances)
    rows, problems, keys = apply_template_review(read_bank(bank), _read_csv(bank / "review_sheet.csv"))
    if problems:
        return {"written": False, "problems": problems}
    with open(bank / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BANK_COLUMNS + CHECK_COLUMNS, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    summary = {"reviewed_directions": len(keys),
               "reviewed_coverage": round(sum(usage[k] for k in keys) / (sum(usage.values()) or 1), 4)}
    manifest_path = bank / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["review"] = summary
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"written": True, **summary}
