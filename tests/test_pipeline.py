"""End to end: generate -> load -> dbt build, then check the health and attribution marts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import ROOT, dbt_build, query

from mta.config import load_rules
from mta.generator import generate
from mta.generator.settings import load_settings
from mta.load import load_synthetic

MODELS = {"first_touch", "last_touch", "linear", "time_decay", "u_shaped", "w_shaped"}


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> dict:
    work = tmp_path_factory.mktemp("pipeline")
    settings = load_settings(ROOT / "config" / "generator.yml")
    summary = generate(settings, work / "synthetic")
    warehouse = work / "warehouse.duckdb"
    load_synthetic(work / "synthetic", warehouse)
    version = dbt_build(work, warehouse)
    health = query(warehouse, "select * from marts.dq_attribution_health")
    assert len(health) == 1
    return {
        "warehouse": warehouse,
        "row": health[0],
        "summary": summary,
        "rules_version": version,
        "settings": settings,
    }


def _zero_touch_ids(warehouse: Path) -> set[str]:
    rows = query(
        warehouse,
        """
        select o.opp_id
        from canonical.canon_opportunities as o
        left join intermediate.int_touch_to_opp as t on t.opp_id = o.opp_id
        where o.is_won and o.opp_type = 'new_business' and t.opp_id is null
        """,
    )
    return {r["opp_id"] for r in rows}


def test_run_metadata(run: dict) -> None:
    row = run["row"]
    assert row["rules_version"] == run["rules_version"]
    assert row["source_system"] == "synthetic"
    assert row["touches_raw"] == run["summary"]["row_counts"]["touches"]
    assert row["won_opps"] > 0 and row["won_usd"] > 0


def test_zero_touch_deals_are_exactly_the_planted_ones(run: dict) -> None:
    planted = set(run["summary"]["planted"]["zero_touch_won_opp_ids"])
    assert _zero_touch_ids(run["warehouse"]) == planted
    assert run["row"]["pct_opps_zero_touch"] == pytest.approx(len(planted) / run["row"]["won_opps"])


def test_every_planted_problem_shows(run: dict) -> None:
    row, dq = run["row"], run["settings"].dq
    assert row["pct_touches_internal"] == pytest.approx(dq["internal_domain_touches"], abs=1e-9)
    assert row["pct_touches_duplicate"] >= dq["duplicate_touches_24h"]
    assert row["pct_won_opps_account_fallback"] > 0
    assert row["pct_credit_account_fallback"] > 0
    assert row["pct_won_opps_association"] > 0
    assert row["pct_touches_unmapped_channel"] > 0
    assert row["pct_leads_unconverted"] > 0
    assert row["pct_touches_excluded_event"] > 0
    assert row["pct_touches_scanner_click"] > 0


def test_fractions_are_in_range(run: dict) -> None:
    for key, value in run["row"].items():
        if key.startswith("pct_"):
            assert 0 <= value <= 1, key


def test_credit_reconciles_for_every_model(run: dict) -> None:
    rows = query(
        run["warehouse"],
        """
        select model, opp_id, sum(credit_usd) as credit, max(amount_usd) as amount
        from marts.fct_attribution
        group by model, opp_id
        """,
    )
    assert {r["model"] for r in rows} == MODELS
    won = run["row"]["won_opps"]
    assert len(rows) == won * len(MODELS)
    for r in rows:
        assert abs(r["credit"] - r["amount"]) <= 0.01, r
    totals = query(
        run["warehouse"],
        "select model, sum(credit_usd) as credit from marts.fct_attribution group by model",
    )
    for t in totals:
        assert t["credit"] == pytest.approx(run["row"]["won_usd"], abs=0.01 * won)


def test_unattributed_rows_are_only_zero_touch_deals(run: dict) -> None:
    rows = query(
        run["warehouse"],
        """
        select distinct opp_id, unattributed_reason, channel
        from marts.fct_attribution where touch_id = 'unattributed'
        """,
    )
    planted = set(run["summary"]["planted"]["zero_touch_won_opp_ids"])
    assert {r["opp_id"] for r in rows} == planted
    assert {r["unattributed_reason"] for r in rows} == {"zero_touch"}
    assert {r["channel"] for r in rows} == {"unattributed"}


def test_channel_and_campaign_aggregates_match_the_fact_table(run: dict) -> None:
    warehouse = run["warehouse"]
    channel_total = query(
        warehouse,
        "select model, sum(credit_usd) as c from marts.agg_channel_credit group by model",
    )
    for t in channel_total:
        assert t["c"] == pytest.approx(run["row"]["won_usd"], rel=1e-9)
    campaign = query(
        warehouse,
        """
        select a.model, sum(a.credit_usd) as agg, max(f.fact) as fact,
               bool_and(a.pipeline_usd >= a.credit_usd - 1e-6) as pipeline_covers_won
        from marts.agg_campaign_credit as a
        inner join (
            select model, sum(credit_usd) as fact
            from marts.fct_attribution where campaign_id is not null group by model
        ) as f on f.model = a.model
        group by a.model
        """,
    )
    assert {r["model"] for r in campaign} == MODELS
    for r in campaign:
        assert r["agg"] == pytest.approx(r["fact"], rel=1e-9)
        assert r["pipeline_covers_won"]


def test_rules_applied_matches_config(run: dict) -> None:
    rows = query(run["warehouse"], "select * from marts.rules_applied")
    assert len(rows) == 1
    assert rows[0]["rules_version"] == run["rules_version"]
    assert rows[0]["source_system"] == "synthetic"
    rules = load_rules(ROOT / "config" / "attribution_rules.yml")
    assert json.loads(rows[0]["rules_json"]) == rules
