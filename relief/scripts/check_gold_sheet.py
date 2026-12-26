"""Checks labelled gold sheets when they are handed in, before `relief gold report` reads them.

    PYTHONPATH=src python scripts/check_gold_sheet.py ORIGINAL.csv FILLED.csv [SECOND.csv]
    PYTHONPATH=src python scripts/check_gold_sheet.py --compare FILLED.csv SECOND.csv

ORIGINAL is the sheet as it was handed out: the empty one, or after `gold second-round` a copy of the file it wrote.
--compare only lists where two sheets differ (annotator_A.csv and annotator_B.csv have different originals). Reported per filled sheet: rows without a label, labels and reasons that don't exist, `no`
without a reason, a reason without `no`, `unsure` without a note, missing or extra rows, and cells that changed although
only label, reason and note may be edited (Excel turns "April 1917" into "Apr-17"). With two filled sheets (e.g. the two
calibration copies) it also lists where they differ. Exit code 1 if something has to be corrected.
"""
from __future__ import annotations

import sys

from relief.csvio import read_csv
from relief.gold import LABELS, REASONS

ANSWERS = ("label", "reason", "note")


def check(original: list[dict], filled: list[dict]) -> tuple[list[str], list[str], int]:
    """(problems that must be corrected, changed cells that don't affect the result, rows without a label)"""
    first = {r["item_id"]: r for r in original}
    problems, changed, seen, empty = [], [], set(), 0
    for row in filled:
        item = row.get("item_id", "")
        if not any(row.values()):
            continue
        if item not in first:
            problems.append(f"{item or '(no item_id)'}: not in the original sheet")
            continue
        if item in seen:
            problems.append(f"{item}: twice")
        seen.add(item)
        label, reason, note = (row.get(k, "") for k in ANSWERS)
        label = label.lower()
        if not label:
            empty += 1
            if reason:
                problems.append(f"{item}: reason {reason!r} without a label")
        elif label not in LABELS:
            problems.append(f"{item}: label {label!r}")
        elif label == "no" and reason not in REASONS:
            problems.append(f"{item}: no with reason {reason!r}")
        elif label != "no" and reason:
            problems.append(f"{item}: {label} with reason {reason!r}")
        elif label == "unsure" and not note:
            problems.append(f"{item}: unsure without a note")
        changed += [f"{item}: {k} {first[item][k]!r} -> {row.get(k)!r}" for k in first[item]
                    if k not in ANSWERS and row.get(k) != first[item][k]]
    problems += [f"{item}: row is missing" for item in first if item not in seen]
    return problems, changed, empty


def differences(a: list[dict], b: list[dict]) -> list[tuple[str, dict, dict]]:
    """Rows both have labelled, with another label or another reason."""
    second = {r["item_id"]: r for r in b}
    return [(r["item_id"], r, second[r["item_id"]]) for r in a
            if r["item_id"] in second and r["label"] and second[r["item_id"]]["label"]
            and (r["label"].lower(), r["reason"]) != (second[r["item_id"]]["label"].lower(), second[r["item_id"]]["reason"])]


def print_differences(a: list[dict], b: list[dict]) -> None:
    found, second = differences(a, b), {r["item_id"] for r in b if r["label"]}
    both = sum(bool(r["label"]) and r["item_id"] in second for r in a)
    print(f"different answers: {len(found)} of {both} rows that both have labelled")
    for item, x, y in found:
        print(f"  {item} {x['subject_label']} - {x['predicate_label']} - {x['object_label']}: "
              f"{x['label']} {x['reason']} | {y['label']} {y['reason']}")
        for row in (x, y):
            if row["note"]:
                print("     note:", row["note"])


def main(paths: list[str]) -> int:
    compare = paths[:1] == ["--compare"]
    paths = paths[1:] if compare else paths
    if len(paths) not in ((2,) if compare else (2, 3)):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        sheets = [read_csv(p) for p in paths]
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    if compare:
        print_differences(*sheets)
        return 0
    original, *filled = sheets
    failed = False
    for path, rows in zip(paths[1:], filled):
        problems, changed, empty = check(original, rows)
        failed |= bool(problems)
        print(f"{path}: {len(rows)} rows, {empty} without a label, {len(problems)} to correct, {len(changed)} changed cells")
        for line in problems:
            print("  correct:", line)
        for line in changed:
            print("  changed:", line)
    if len(filled) == 2:
        print_differences(*filled)
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
