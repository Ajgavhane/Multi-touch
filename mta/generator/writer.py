"""Deterministic CSV / JSON output for the synthetic dataset."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"


def ts(value: int | None) -> str:
    return "" if value is None else datetime.fromtimestamp(value, UTC).strftime(TIMESTAMP_FORMAT)


def day(value: int | None) -> str:
    return "" if value is None else datetime.fromtimestamp(value, UTC).strftime(DATE_FORMAT)


def money(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


def flag(value: bool) -> str:
    return "true" if value else "false"


def text(value: str | None) -> str:
    return "" if value is None else value


def write_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence[str]]) -> int:
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            if len(row) != len(header):
                raise ValueError(f"{path.name}: row has {len(row)} fields, header {len(header)}")
            writer.writerow(row)
            count += 1
    return count


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
