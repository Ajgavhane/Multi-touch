"""Golden fixture: hand-computed shares (fixtures/golden/expected.csv) match fct_attribution."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from helpers import ROOT, dbt_build, query

from mta.load import load_synthetic

GOLDEN = ROOT / "fixtures" / "golden"


@pytest.fixture(scope="module")
def actual(tmp_path_factory: pytest.TempPathFactory) -> dict[tuple[str, str, str], float]:
    work = tmp_path_factory.mktemp("golden")
    warehouse = work / "golden.duckdb"
    load_synthetic(GOLDEN, warehouse)
    # golden_expected enables the dbt singular test golden_fixture_matches as well.
    dbt_build(
        work,
        warehouse,
        rules_path=GOLDEN / "attribution_rules.yml",
        extra_vars={"golden_expected": str((GOLDEN / "expected.csv").resolve())},
    )
    rows = query(
        warehouse, "select opp_id, touch_id, model, credit_share from marts.fct_attribution"
    )
    return {(r["opp_id"], r["touch_id"], r["model"]): r["credit_share"] for r in rows}


def _expected() -> dict[tuple[str, str, str], float]:
    with (GOLDEN / "expected.csv").open(encoding="utf-8", newline="") as handle:
        return {
            (r["opp_id"], r["touch_id"], r["model"]): float(r["credit_share"])
            for r in csv.DictReader(handle)
        }


def test_same_rows(actual: dict) -> None:
    expected = _expected()
    assert sorted(set(actual) - set(expected)) == []
    assert sorted(set(expected) - set(actual)) == []


def test_same_shares(actual: dict) -> None:
    for key, share in _expected().items():
        assert actual[key] == pytest.approx(share, abs=1e-9), key


def test_expected_shares_sum_to_one() -> None:
    totals: dict[tuple[str, str], float] = {}
    for (opp, _touch, model), share in _expected().items():
        totals[(opp, model)] = totals.get((opp, model), 0.0) + share
    assert len(totals) == 6 * 6
    for key, total in totals.items():
        assert total == pytest.approx(1.0, abs=1e-9), key


def test_fixture_files_are_complete() -> None:
    names = {p.stem for p in Path(GOLDEN).glob("*.csv")}
    assert {"accounts", "contacts", "leads", "campaigns", "touches", "opportunities"} <= names
