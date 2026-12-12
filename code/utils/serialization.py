"""CSV/JSON serialization helpers for the exact output contract."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .. import config
from ..schemas import CaseResult


def write_output_csv(results: list[CaseResult], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=config.OUTPUT_HEADER, lineterminator="\n")
        writer.writeheader()
        for result in results:
            writer.writerow(result.to_csv_row())
    return len(results)


def write_json(payload, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def read_output_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != config.OUTPUT_HEADER:
            raise ValueError(f"unexpected header in {path}: {reader.fieldnames}")
        return list(reader)
