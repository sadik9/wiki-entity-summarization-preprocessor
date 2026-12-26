"""CSV files that people edit: Excel saves with or without a BOM, and with ';' under some regional settings."""
from __future__ import annotations

import csv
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
