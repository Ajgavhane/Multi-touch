"""Load generated CSVs into the warehouse's raw_synthetic schema (all columns as VARCHAR).

Raw tables keep source values as text, like the CRM extracts; dbt staging models cast them.
Re-running replaces the tables, so a load is idempotent.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from mta.generator import OUTPUT_FILES

RAW_SCHEMA = "raw_synthetic"


class LoadError(RuntimeError):
    """Raised when input files are missing or do not match the expected columns."""


def _sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def load_synthetic(input_dir: Path | str, warehouse: Path | str) -> dict[str, int]:
    """Replace raw_synthetic.<table> from <input_dir>/<table>.csv; return row counts."""
    input_dir = Path(input_dir)
    missing = [f"{name}.csv" for name in OUTPUT_FILES if not (input_dir / f"{name}.csv").is_file()]
    if missing:
        raise LoadError(f"{input_dir} is missing {', '.join(missing)}; run `mta generate` first")

    warehouse = Path(warehouse)
    warehouse.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with duckdb.connect(str(warehouse)) as con:
        con.execute(f"create schema if not exists {RAW_SCHEMA}")
        for name, columns in OUTPUT_FILES.items():
            path = _sql_string(str((input_dir / f"{name}.csv").resolve()))
            relation = f"read_csv({path}, header = true, all_varchar = true, auto_detect = true)"
            found = [row[0] for row in con.execute(f"describe select * from {relation}").fetchall()]
            if found != list(columns):
                raise LoadError(f"{name}.csv has columns {found}, expected {list(columns)}")
            con.execute(f"create or replace table {RAW_SCHEMA}.{name} as select * from {relation}")
            counts[name] = con.execute(f"select count(*) from {RAW_SCHEMA}.{name}").fetchone()[0]
    return counts
