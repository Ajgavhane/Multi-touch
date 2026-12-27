"""Shared helpers: run `dbt build` against a throwaway warehouse."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mta.config import load_rules, rules_version

ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = ROOT / "dbt"
DEFAULT_RULES = ROOT / "config" / "attribution_rules.yml"


def dbt_executable() -> str:
    found = shutil.which("dbt", path=str(Path(sys.executable).parent)) or shutil.which("dbt")
    if found is None:
        pytest.fail("dbt executable not found next to the Python interpreter")
    return found


def dbt_build(
    work: Path,
    warehouse: Path,
    rules_path: Path = DEFAULT_RULES,
    extra_vars: dict[str, Any] | None = None,
) -> str:
    """Run dbt build on `warehouse`; fail the test with dbt's output if it fails.

    Returns the rules_version used.
    """
    rules = load_rules(rules_path)
    version = rules_version(rules)
    dbt_vars = {"source_system": "synthetic", "rules_version": version, "rules": rules}
    dbt_vars.update(extra_vars or {})
    env = {**os.environ, "MTA_DUCKDB_PATH": str(warehouse), "DO_NOT_TRACK": "1"}
    command = [
        dbt_executable(),
        "build",
        "--project-dir",
        str(DBT_DIR),
        "--profiles-dir",
        str(DBT_DIR),
        "--target-path",
        str(work / "target"),
        "--log-path",
        str(work / "logs"),
        "--vars",
        json.dumps(dbt_vars),
    ]
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]
    return version


def query(warehouse: Path, sql: str) -> list[dict[str, Any]]:
    import duckdb

    with duckdb.connect(str(warehouse), read_only=True) as con:
        cursor = con.execute(sql)
        columns = [d[0] for d in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
