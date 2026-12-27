from __future__ import annotations

import copy
import csv
from pathlib import Path

import pytest
import yaml

from mta.generator.settings import (
    CHANNELS,
    GeneratorConfigError,
    load_settings,
    parse_settings,
)

ROOT = Path(__file__).resolve().parent.parent
GENERATOR_PATH = ROOT / "config" / "generator.yml"


@pytest.fixture
def raw() -> dict:
    return yaml.safe_load(GENERATOR_PATH.read_text(encoding="utf-8"))


def test_default_settings_load() -> None:
    settings = load_settings(GENERATOR_PATH)
    assert settings.accounts == 400
    assert settings.opportunities == 250
    assert settings.target_touches == 15000
    assert set(settings.channel_lift) == set(CHANNELS)
    assert settings.as_of.isoformat() == "2026-12-01T00:00:00+00:00"


def test_internal_domain_is_in_seed() -> None:
    settings = load_settings(GENERATOR_PATH)
    with (ROOT / "dbt" / "seeds" / "internal_domains.csv").open(encoding="utf-8") as handle:
        domains = {row["domain"] for row in csv.DictReader(handle)}
    assert settings.internal_domain in domains


def test_mapped_types_are_in_channel_map_and_unmapped_ones_are_not() -> None:
    settings = load_settings(GENERATOR_PATH)
    with (ROOT / "dbt" / "seeds" / "channel_map.csv").open(encoding="utf-8") as handle:
        mapped = {
            row["match_value"].lower(): row["channel"]
            for row in csv.DictReader(handle)
            if row["match_field"] == "campaign_type"
        }
    for channel, types in settings.campaign_source_types.items():
        for source_type in types:
            assert mapped[source_type.lower()] == channel
    for source_type in settings.unmapped_campaign_types:
        assert source_type.lower() not in mapped


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.pop("seed"), "missing keys"),
        (lambda r: r.update(typo=1), "unknown keys"),
        (lambda r: r["volumes"].update(accounts=260), "accounts must be >="),
        (lambda r: r["campaigns_per_channel"].update(webinar=9), "must sum to volumes.campaigns"),
        (lambda r: r["data_quality"].update(duplicate_touches_24h=1.5), "between 0 and 1"),
        (lambda r: r["opportunities"].update(cycle_days=[300, 100]), "low must be <= high"),
        (lambda r: r["opportunities"]["opp_type_weights"].update(renewal=0.5), "must sum to 1"),
        (lambda r: r["event_mix"].update(webinar={"registered": 1.0}), "engaged event"),
        (lambda r: r["event_mix"]["paid_ad"].update(teleported=0.0), "unknown events"),
        (lambda r: r["channel_lift"].update(webinar=0), "must be a number >"),
        (lambda r: r.update(as_of="yesterday"), "ISO date"),
    ],
)
def test_invalid_settings_are_refused(raw: dict, mutate, message: str) -> None:
    broken = copy.deepcopy(raw)
    mutate(broken)
    with pytest.raises(GeneratorConfigError, match=message):
        parse_settings(broken)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(GeneratorConfigError, match="not found"):
        load_settings(tmp_path / "missing.yml")
