"""CSV files that people edit: Excel saves with or without a BOM, and with ';' under some regional settings. And JSON lines."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def read_csv(path: Path | str) -> list[dict]:
    with open(path, "rb") as f:
        try:
            f.read().decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"{path} is not UTF-8; save it as 'CSV UTF-8' (in Excel a separate file type)") from error
    with open(path, encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        f.seek(0)
        delimiter = ";" if header.count(";") > header.count(",") else ","
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k}
                for row in csv.DictReader(f, delimiter=delimiter)]


def read_table(path: Path | str, columns: tuple) -> list[dict]:
    """read_csv for a file that must have rows and these columns."""
    rows = read_csv(path)
    if not rows:
        raise ValueError(f"{path} has no rows")
    missing = [c for c in columns if c not in rows[0]]
    if missing:
        raise ValueError(f"{path} has no column {', '.join(missing)}; its columns are {', '.join(rows[0])}")
    return rows


def read_jsonl(path: Path | str, fields: tuple = ()) -> list[dict]:
    """One JSON object per line, each with these fields."""
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    raise ValueError(f"{path}, line {number}: not complete JSON; is the file cut off?") from None
                missing = [x for x in fields if x not in row]
                if missing:
                    raise ValueError(f"{path}, line {number}: no {', '.join(missing)}; is it the right file?")
                rows.append(row)
    except UnicodeDecodeError as error:
        raise ValueError(f"{path} is not UTF-8") from error
    if not rows:
        raise ValueError(f"{path} is empty")
    return rows
