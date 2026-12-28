"""Refuse to publish a dashboard built from anything but synthetic data.

The public GitHub Pages site must never show real CRM data. `mta assert-synthetic` runs before
the dashboard build in the Pages workflow and fails unless every check below passes.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

ALLOWED_RAW_SCHEMA = "raw_synthetic"
CANONICAL_SCHEMA = "canonical"
HEALTH_TABLE = "marts.dq_attribution_health"


class PublishGuardError(RuntimeError):
    """Raised when the warehouse holds, or may hold, non-synthetic data."""


def assert_synthetic(warehouse: Path | str) -> dict[str, int]:
    """Check the warehouse holds synthetic data only; return canonical row counts per table."""
    warehouse = Path(warehouse)
    if not warehouse.is_file():
        raise PublishGuardError(f"warehouse not found: {warehouse}")

    problems: list[str] = []
    counts: dict[str, int] = {}
    with duckdb.connect(str(warehouse), read_only=True) as con:
        raw_schemas = sorted(
            row[0]
            for row in con.execute(
                "select distinct schema_name from information_schema.schemata "
                "where schema_name like 'raw\\_%' escape '\\'"
            ).fetchall()
        )
        foreign = [name for name in raw_schemas if name != ALLOWED_RAW_SCHEMA]
        if foreign:
            problems.append(f"non-synthetic raw schemas present: {', '.join(foreign)}")

        tables = [
            row[0]
            for row in con.execute(
                "select distinct table_name from information_schema.columns "
                "where table_schema = ? and column_name = 'source_system' order by 1",
                [CANONICAL_SCHEMA],
            ).fetchall()
        ]
        if not tables:
            problems.append(f"no {CANONICAL_SCHEMA} tables with a source_system column; run dbt")
        for table in tables:
            total, other = con.execute(
                f"select count(*), count(*) filter (where source_system is distinct from "
                f"'synthetic') from {CANONICAL_SCHEMA}.\"{table}\""
            ).fetchone()
            counts[table] = total
            if other:
                problems.append(f"{CANONICAL_SCHEMA}.{table}: {other} non-synthetic rows")

        try:
            health = con.execute(f"select distinct source_system from {HEALTH_TABLE}").fetchall()
        except duckdb.CatalogException:
            problems.append(f"{HEALTH_TABLE} not found; run dbt")
        else:
            if health != [("synthetic",)]:
                values = ", ".join(str(row[0]) for row in health) or "no rows"
                problems.append(f"{HEALTH_TABLE} source_system is {values}, not synthetic")

    if problems:
        raise PublishGuardError("refusing to publish: " + "; ".join(problems))
    return counts
