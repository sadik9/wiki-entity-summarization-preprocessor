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
import shutil
import time
from collections import Counter, defaultdict
from pathlib import Path

from relief.csvio import read_csv as _read_csv
from relief.template_checks import CHECK_COLUMNS, read_bank
from relief.templates import BANK_COLUMNS, format_issue

TEMPLATE_DECISIONS = {"ok", "fix", "generic"}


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
        listed = {t.strip() for t in row.get("usable_templates", "").split("|") if t.strip()}
        decided[key] = (decision, corrected, listed)
    out = []
    reviewed_texts = {(r["property_id"], r["direction"], r["template"]) for r in bank_rows if r["source"] == "reviewed"}
    for row in bank_rows:
        key = (row["property_id"], row["direction"])
        if key in decided and row["source"] in ("generated", "reviewed"):
            decision, _, listed = decided[key]
            if row["source"] == "reviewed" and (decision != "ok" or (listed and row["template"] not in listed)):
                continue                      # replaced by this import; ok keeps exactly the templates the sheet showed
            # a sentence an earlier review wrote out again isn't switched on a second time as the generated one
            if decision == "ok" and row["template"] in listed and (row["source"] == "reviewed" or (*key, row["template"]) not in reviewed_texts):
                row = {**row, "usable": True}
        if row["source"] == "generated" and key in decided:
            decision = decided[key][0]
            row = {**row, "reviewed": True}
            if decision in ("fix", "generic"):
                row["usable"] = False
        out.append(row)
    for (pid, direction), (decision, corrected, _) in decided.items():
        for rank, t in enumerate(corrected if decision == "fix" else [], 1):
            out.append({"template_id": f"{pid}:{direction}:r{rank}", "property_id": pid, "direction": direction,
                        "rank": rank, "template": t, "source": "reviewed", "format_ok": True, "format_issue": "",
                        "reviewed": True, "usable": True})
    return out, problems, set(decided)


REMOVED_COLUMNS = ["row", "property_id", "label", "description", "direction", "examples", "removed_template",
                   "templates_now", "original_note", "suggestion", "suggestion_reason", "decision", "note"]


def removed_rows(sheet: list[dict]) -> list[dict]:
    """Top-up review (2026-12-08): every generated template that a fix/generic decision removed, one row each, for a
    keep/drop decision under the corrected rule (docs/template-review-guidelines.md §5, tests 2-3)."""
    out = []
    for row in sheet:
        if row.get("decision", "").lower() not in ("fix", "generic"):
            continue
        before = [t.strip() for t in row["usable_templates"].split("|") if t.strip()]
        now = [t.strip() for t in row.get("corrected_templates", "").split("|") if t.strip()]
        for template in before:
            if template not in now:
                out.append({"row": len(out) + 1, "property_id": row["property_id"], "label": row["label"],
                            "description": row["description"], "direction": row["direction"],
                            "examples": row["examples"], "removed_template": template,
                            "templates_now": " | ".join(now) or "(generic sentence only)",
                            "original_note": row.get("note", ""), "suggestion": "", "suggestion_reason": "",
                            "decision": "", "note": ""})
    return out


def merge_removed(sheet: list[dict], removed: list[dict]) -> tuple[list[dict], list[str], int]:
    """Templates marked `keep` go back into their row's corrected_templates (a `generic` row becomes `fix`).
    Returns the new sheet, problems (unknown decision, undecided row, format error) and the number restored."""
    problems, keep = [], defaultdict(list)
    for n, r in enumerate(removed, 2):
        decision = r.get("decision", "").lower()
        if decision not in ("keep", "drop"):
            problems.append(f"removed_review.csv line {n} ({r['property_id']} {r['direction']}): "
                            f"decision must be keep or drop, not {decision!r}")
        elif decision == "keep":
            issue = format_issue(r["removed_template"], r["direction"])
            if issue:
                problems.append(f"removed_review.csv line {n}: {r['removed_template']!r} fails the format check ({issue})")
            keep[(r["property_id"], r["direction"])].append(r["removed_template"])
    out, restored = [], 0
    for row in sheet:
        row = dict(row)
        extra = keep.get((row["property_id"], row["direction"]), [])
        if extra:
            now = [t.strip() for t in row.get("corrected_templates", "").split("|") if t.strip()]
            added = [t for t in extra if t not in now]
            restored += len(added)
            row["corrected_templates"] = " | ".join(now + added)
            row["decision"] = "fix"
        out.append(row)
    return out, problems, restored


def reviewed_rows(bank_rows: list[dict]) -> set:
    """(property, direction) rows a person has reviewed, whichever review it was."""
    return {(r["property_id"], r["direction"]) for r in bank_rows
            if r["source"] != "generic" and str(r.get("reviewed")) == "True"}


def new_version(source: Path, target: Path) -> dict:
    """Copy a bank for a top-up review, so the old version is never changed: bank.tsv and a manifest that names its
    parent. The old review sheet stays with the old bank."""
    if target.exists():
        raise FileExistsError(f"{target} exists already; a bank version is never overwritten")
    target.mkdir(parents=True)
    shutil.copy(source / "bank.tsv", target / "bank.tsv")
    path = source / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    manifest["based_on"] = {"bank": source.name, "review": manifest.pop("review", None),
                            "earlier": manifest.get("based_on"), "copied_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"written": str(target), "based_on": source.name}


def reviewed_coverage(bank_rows: list[dict], instances: list[dict], top: int = 25) -> dict:
    """Share of a run's instances whose (property, direction) row was reviewed, and the most used unreviewed rows:
    the top-up review list for new seeds (plan: reviewed share >= 99%)."""
    reviewed = reviewed_rows(bank_rows)
    usage = Counter((i["predicate"], "forward" if i["root_is_subject"] else "inverse") for i in instances)
    total = sum(usage.values()) or 1
    missing = sorted(((n, k) for k, n in usage.items() if k not in reviewed), reverse=True)
    return {"instances": sum(usage.values()), "directions": len(usage),
            "reviewed_coverage": round(sum(n for k, n in usage.items() if k in reviewed) / total, 4),
            "unreviewed_directions": len(missing),
            "unreviewed_top": [{"property_id": k[0], "direction": k[1], "instances": n,
                                "share": round(n / total, 4)} for n, k in missing[:top]]}


def apply_review(bank: Path, instances: list[dict], sheet: Path | None = None) -> dict:
    usage = Counter((i["predicate"], "forward" if i["root_is_subject"] else "inverse") for i in instances)
    rows, problems, keys = apply_template_review(read_bank(bank), _read_csv(sheet or bank / "review_sheet.csv"))
    if problems:
        return {"written": False, "problems": problems}
    with open(bank / "bank.tsv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BANK_COLUMNS + CHECK_COLUMNS, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    reviewed = reviewed_rows(rows) | keys                                # earlier reviews of this bank's parents count too
    summary = {"reviewed_directions": len(reviewed), "in_this_sheet": len(keys),
               "reviewed_coverage": round(sum(usage[k] for k in reviewed) / (sum(usage.values()) or 1), 4)}
    manifest_path = bank / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["review"] = summary
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"written": True, **summary}
