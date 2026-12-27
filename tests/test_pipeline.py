"""End to end: generate -> load -> dbt build -> planted problems show in dq_attribution_health."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from mta.config import load_rules, rules_version
from mta.generator import generate
from mta.generator.settings import load_settings
from mta.load import load_synthetic

ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = ROOT / "dbt"


def _dbt_executable() -> str:
    found = shutil.which("dbt", path=str(Path(sys.executable).parent)) or shutil.which("dbt")
    if found is None:
        pytest.fail("dbt executable not found next to the Python interpreter")
    return found


@pytest.fixture(scope="module")
def health(tmp_path_factory: pytest.TempPathFactory) -> dict:
    work = tmp_path_factory.mktemp("pipeline")
    settings = load_settings(ROOT / "config" / "generator.yml")
    summary = generate(settings, work / "synthetic")
    warehouse = work / "warehouse.duckdb"
    load_synthetic(work / "synthetic", warehouse)

    rules = load_rules(ROOT / "config" / "attribution_rules.yml")
    dbt_vars = {"source_system": "synthetic", "rules_version": rules_version(rules), "rules": rules}
    env = {**os.environ, "MTA_DUCKDB_PATH": str(warehouse), "DO_NOT_TRACK": "1"}
    command = [
        _dbt_executable(),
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
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]

    with duckdb.connect(str(warehouse), read_only=True) as con:
        cursor = con.execute("select * from marts.dq_attribution_health")
        rows = cursor.fetchall()
        columns = [d[0] for d in cursor.description]
        zero_touch = {
            r[0]
            for r in con.execute(
                """
                select o.opp_id
                from canonical.canon_opportunities as o
                left join intermediate.int_touch_to_opp as t on t.opp_id = o.opp_id
                where o.is_won and o.opp_type = 'new_business' and t.opp_id is null
                """
            ).fetchall()
        }
    assert len(rows) == 1
    return {
        "row": dict(zip(columns, rows[0], strict=True)),
        "summary": summary,
        "rules_version": dbt_vars["rules_version"],
        "zero_touch": zero_touch,
        "settings": settings,
    }


def test_run_metadata(health: dict) -> None:
    row = health["row"]
    assert row["rules_version"] == health["rules_version"]
    assert row["source_system"] == "synthetic"
    assert row["touches_raw"] == health["summary"]["row_counts"]["touches"]
    assert row["won_opps"] > 0 and row["won_usd"] > 0


def test_zero_touch_deals_are_exactly_the_planted_ones(health: dict) -> None:
    assert health["zero_touch"] == set(health["summary"]["planted"]["zero_touch_won_opp_ids"])
    assert health["row"]["pct_opps_zero_touch"] == pytest.approx(
        len(health["zero_touch"]) / health["row"]["won_opps"]
    )


def test_every_planted_problem_shows(health: dict) -> None:
    row, dq = health["row"], health["settings"].dq
    assert row["pct_touches_internal"] == pytest.approx(dq["internal_domain_touches"], abs=1e-9)
    assert row["pct_touches_duplicate"] >= dq["duplicate_touches_24h"]
    assert row["pct_won_opps_account_fallback"] > 0
    assert row["pct_won_opps_association"] > 0
    assert row["pct_touches_unmapped_channel"] > 0
    assert row["pct_leads_unconverted"] > 0
    assert row["pct_touches_excluded_event"] > 0
    assert row["pct_touches_scanner_click"] > 0


def test_fractions_are_in_range(health: dict) -> None:
    for key, value in health["row"].items():
        if key.startswith("pct_"):
            assert 0 <= value <= 1, key
