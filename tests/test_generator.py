from __future__ import annotations

import csv
import dataclasses
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from mta.generator import OUTPUT_FILES, generate
from mta.generator.outcomes import solve_intercept
from mta.generator.settings import load_settings

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = load_settings(ROOT / "config" / "generator.yml")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _read(directory: Path, name: str) -> list[dict[str, str]]:
    with (directory / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("synthetic")
    summary = generate(SETTINGS, out)
    return out, summary


@pytest.fixture(scope="module")
def tables(dataset: tuple[Path, dict]) -> dict[str, list[dict[str, str]]]:
    out, _ = dataset
    return {name: _read(out, name) for name in OUTPUT_FILES}


def test_same_seed_is_byte_identical(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    out, _ = dataset
    generate(SETTINGS, tmp_path)
    for name in [*OUTPUT_FILES, "ground_truth"]:
        suffix = "json" if name == "ground_truth" else "csv"
        assert (out / f"{name}.{suffix}").read_bytes() == (
            tmp_path / f"{name}.{suffix}"
        ).read_bytes()


def test_other_seed_differs(dataset: tuple[Path, dict], tmp_path: Path) -> None:
    out, _ = dataset
    generate(dataclasses.replace(SETTINGS, seed=SETTINGS.seed + 1), tmp_path)
    assert (out / "touches.csv").read_bytes() != (tmp_path / "touches.csv").read_bytes()


def test_headers(tables: dict) -> None:
    for name, columns in OUTPUT_FILES.items():
        assert tuple(tables[name][0].keys()) == columns, name


def test_volumes_match_config(tables: dict) -> None:
    assert len(tables["accounts"]) == SETTINGS.accounts
    assert len(tables["opportunities"]) == SETTINGS.opportunities
    assert len(tables["campaigns"]) == SETTINGS.campaigns
    target = SETTINGS.target_touches
    assert abs(len(tables["touches"]) - target) <= 0.05 * target
    low, high = SETTINGS.contacts_per_opp_account
    other_low, other_high = SETTINGS.contacts_per_other_account
    n_opps, n_other = SETTINGS.opportunities, SETTINGS.accounts - SETTINGS.opportunities
    n_contacts = len(tables["contacts"])
    assert n_opps * low + n_other * other_low <= n_contacts
    assert n_contacts <= n_opps * high + n_other * other_high + 0.1 * n_opps
    win_rate = sum(o["is_won"] == "true" for o in tables["opportunities"]) / n_opps
    assert abs(win_rate - SETTINGS.base_win_rate) < 0.08


def test_ids_are_unique(tables: dict) -> None:
    for name, key in [
        ("accounts", "account_id"),
        ("contacts", "contact_id"),
        ("leads", "lead_id"),
        ("campaigns", "campaign_id"),
        ("touches", "touch_id"),
        ("opportunities", "opp_id"),
    ]:
        ids = [row[key] for row in tables[name]]
        assert len(ids) == len(set(ids)), name
    pairs = [(r["opp_id"], r["contact_id"]) for r in tables["opp_contacts"]]
    assert len(pairs) == len(set(pairs))


def test_every_touch_has_exactly_one_person(tables: dict) -> None:
    for touch in tables["touches"]:
        assert bool(touch["contact_id"]) != bool(touch["lead_id"])


def test_opportunities_close_after_creation_and_before_as_of(tables: dict) -> None:
    as_of = SETTINGS.as_of.replace(tzinfo=None)
    for opp in tables["opportunities"]:
        created = datetime.strptime(opp["created_at"], TIME_FORMAT)
        closed = datetime.strptime(opp["closed_at"], TIME_FORMAT)
        days = (closed - created).days
        assert SETTINGS.cycle_days[0] <= days <= SETTINGS.cycle_days[1]
        assert closed <= as_of
        assert 0 < float(opp["amount_usd"]) <= SETTINGS.amount_cap_usd


def test_planted_data_quality_problems(dataset: tuple[Path, dict], tables: dict) -> None:
    _, summary = dataset
    planted = summary["planted"]
    total = len(tables["touches"])
    dq = SETTINGS.dq

    # 30% of opportunities have no contact roles; about half of those use another email domain.
    with_roles = {r["opp_id"] for r in tables["opp_contacts"]}
    no_roles = SETTINGS.opportunities - len(with_roles)
    assert no_roles == planted["opps_without_contact_roles"]
    assert abs(no_roles / SETTINGS.opportunities - dq["opps_without_contact_roles"]) < 0.07
    assert planted["opps_alt_email_domain"] > 0

    # Leads: unconverted (half matchable by email) and converted.
    leads = planted["lead_touches"]
    unconverted = leads["unconverted_matchable"] + leads["unconverted_unmatchable"]
    assert unconverted == round(dq["touches_on_unconverted_leads"] * total)
    assert abs(leads["unconverted_matchable"] / unconverted - 0.5) < 0.1
    assert leads["converted"] == round(dq["touches_on_converted_leads"] * total)
    contact_emails = {c["email"] for c in tables["contacts"]}
    lead_rows = tables["leads"]
    assert any(lead["converted_contact_id"] for lead in lead_rows)
    assert any(
        not lead["converted_contact_id"] and lead["email"] in contact_emails for lead in lead_rows
    )
    assert any(
        not lead["converted_contact_id"] and lead["email"] not in contact_emails
        for lead in lead_rows
    )

    # Zero-touch won deals, duplicates, internal touches, unmapped campaign types.
    won_new = [
        o
        for o in tables["opportunities"]
        if o["is_won"] == "true" and o["opp_type"] == "new_business"
    ]
    assert len(planted["zero_touch_won_opp_ids"]) == max(1, round(0.05 * len(won_new)))
    assert planted["duplicate_touches"] == round(dq["duplicate_touches_24h"] * total)
    internal = {
        c["contact_id"] for c in tables["contacts"] if c["email"].endswith(SETTINGS.internal_domain)
    }
    internal_touches = sum(t["contact_id"] in internal for t in tables["touches"])
    assert internal_touches == round(dq["internal_domain_touches"] * total)
    unmapped = {c["source_type"] for c in tables["campaigns"]} & set(
        SETTINGS.unmapped_campaign_types
    )
    assert unmapped
    assert len(planted["unmapped_campaign_ids"]) == round(dq["unmapped_campaign_types"] * 40)

    # Noise the rules must drop: opens, deliveries, registrations, scanner clicks.
    events = Counter(t["touch_event"] for t in tables["touches"])
    for noise in ("opened", "delivered", "registered", "call_attempted"):
        assert events[noise] > 0
    assert planted["scanner_clicks"] > 0

    # Contacts without an account (resolved by domain) and websites with scheme / www.
    assert (
        sum(not c["account_id"] for c in tables["contacts"]) == planted["contacts_missing_account"]
    )
    assert planted["contacts_missing_account"] > 0
    assert any(a["domain"].startswith("https://www.") for a in tables["accounts"])


def test_ground_truth_file(dataset: tuple[Path, dict]) -> None:
    out, summary = dataset
    truth = json.loads((out / "ground_truth.json").read_text(encoding="utf-8"))
    assert truth == json.loads(json.dumps(summary))
    assert truth["lift_ranking"][:3] == ["webinar", "referral_partner", "cold_email"]
    assert truth["channel_lift"] == SETTINGS.channel_lift


def test_solve_intercept_hits_target() -> None:
    import numpy as np

    log_odds = np.log(np.array([1.0, 1.6, 2.0, 1.3, 1.1]))
    intercept = solve_intercept(log_odds, 0.25)
    mean = (1 / (1 + np.exp(-(intercept + log_odds)))).mean()
    assert abs(mean - 0.25) < 1e-9
    with pytest.raises(ValueError):
        solve_intercept(log_odds, 1.0)
