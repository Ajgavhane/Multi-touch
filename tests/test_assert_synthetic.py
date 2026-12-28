"""The publish guard must pass synthetic warehouses and refuse anything else."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from mta.cli import main
from mta.publish_guard import PublishGuardError, assert_synthetic


def _warehouse(path: Path, source: str = "synthetic", extra_sql: str = "") -> Path:
    with duckdb.connect(str(path)) as con:
        con.execute("create schema raw_synthetic")
        con.execute("create schema canonical")
        con.execute("create schema marts")
        con.execute(
            "create table canonical.canon_opportunities as "
            "select 'syn_opp_1' as opp_id, 'synthetic' as source_system "
            f"union all select 'opp_2', '{source}'"
        )
        con.execute("create table canonical.canon_opp_contacts as select 'syn_opp_1' as opp_id")
        con.execute(
            "create table marts.dq_attribution_health as "
            f"select '{source}' as source_system, 1 as won_opps"
        )
        if extra_sql:
            con.execute(extra_sql)
    return path


def test_synthetic_warehouse_passes(tmp_path: Path) -> None:
    counts = assert_synthetic(_warehouse(tmp_path / "w.duckdb"))
    assert counts == {"canon_opportunities": 2}


def test_cli_reports_ok(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    warehouse = _warehouse(tmp_path / "w.duckdb")
    assert main(["assert-synthetic", "--warehouse", str(warehouse)]) == 0
    assert "synthetic data only" in capsys.readouterr().out


def test_non_synthetic_rows_are_refused(tmp_path: Path) -> None:
    with pytest.raises(PublishGuardError) as exc:
        assert_synthetic(_warehouse(tmp_path / "w.duckdb", source="salesforce"))
    message = str(exc.value)
    assert "canonical.canon_opportunities: 1 non-synthetic rows" in message
    assert "source_system is salesforce" in message


def test_null_source_system_is_refused(tmp_path: Path) -> None:
    warehouse = _warehouse(
        tmp_path / "w.duckdb",
        extra_sql="insert into canonical.canon_opportunities values ('x', null)",
    )
    with pytest.raises(PublishGuardError, match="canon_opportunities: 1 non-synthetic rows"):
        assert_synthetic(warehouse)


def test_crm_raw_schema_is_refused(tmp_path: Path) -> None:
    warehouse = _warehouse(tmp_path / "w.duckdb", extra_sql="create schema raw_salesforce")
    with pytest.raises(
        PublishGuardError, match="non-synthetic raw schemas present: raw_salesforce"
    ):
        assert_synthetic(warehouse)


def test_missing_health_mart_is_refused(tmp_path: Path) -> None:
    warehouse = _warehouse(
        tmp_path / "w.duckdb", extra_sql="drop table marts.dq_attribution_health"
    )
    with pytest.raises(PublishGuardError, match="dq_attribution_health not found"):
        assert_synthetic(warehouse)


def test_missing_warehouse_fails_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["assert-synthetic", "--warehouse", str(tmp_path / "none.duckdb")]) == 2
    assert "warehouse not found" in capsys.readouterr().err
