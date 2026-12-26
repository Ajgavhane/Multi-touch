from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from mta.cli import main
from mta.config import ConfigError, load_rules, rules_version, validate_rules

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "config" / "attribution_rules.yml"
GENERATOR_PATH = ROOT / "config" / "generator.yml"


@pytest.fixture
def rules() -> dict:
    return load_rules(RULES_PATH)


def test_default_rules_load(rules: dict) -> None:
    assert rules["window"]["lookback_days"] == 180
    assert rules["identity"]["precedence"] == ["contact_role", "association", "account_fallback"]
    assert rules["models"]["time_decay_half_life_days"] == 30
    assert rules["zero_touch_channel"] == "unattributed"


def test_hash_is_stable_and_short(rules: dict) -> None:
    first = rules_version(rules)
    assert first == rules_version(copy.deepcopy(rules))
    assert len(first) == 12
    assert all(c in "0123456789abcdef" for c in first)


def test_hash_ignores_key_order_and_formatting(rules: dict, tmp_path: Path) -> None:
    reordered = dict(reversed(list(rules.items())))
    path = tmp_path / "rules.yml"
    path.write_text(yaml.safe_dump(reordered, default_flow_style=True), encoding="utf-8")
    assert rules_version(load_rules(path)) == rules_version(rules)


def test_hash_changes_with_values(rules: dict) -> None:
    changed = copy.deepcopy(rules)
    changed["window"]["lookback_days"] = 90
    assert rules_version(changed) != rules_version(rules)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.pop("window"), "missing keys: window"),
        (lambda r: r.update(extra=1), "unknown keys: extra"),
        (lambda r: r["window"].update(lookbak_days=90), "unknown keys: lookbak_days"),
        (lambda r: r["window"].update(lookback_days=0), "window.lookback_days"),
        (lambda r: r["window"].update(lookback_days=True), "window.lookback_days"),
        (lambda r: r["scope"].update(include_lost="no"), "scope.include_lost"),
        (lambda r: r["scope"].update(opp_types=["upsell"]), "scope.opp_types"),
        (lambda r: r["identity"].update(account_fallback_weight=0), "account_fallback_weight"),
        (lambda r: r["identity"].update(account_fallback_weight=1.5), "account_fallback_weight"),
        (
            lambda r: r["identity"].update(precedence=["contact_role", "contact_role"]),
            "duplicate",
        ),
        (lambda r: r["models"]["u_shaped"].update(first=0.5), "must sum to 1"),
        (lambda r: r["models"]["u_shaped"].update(last=0.4), "exactly the keys"),
        (lambda r: r["models"]["w_shaped"].pop("lead_creation"), "exactly the keys"),
        (lambda r: r["models"].update(time_decay_half_life_days=-1), "time_decay"),
        (lambda r: r["models"].update(shapley_max_channels=25), "shapley_max_channels"),
        (lambda r: r["touch_events"]["exclude"].append("clicked"), "overlap: clicked"),
        (lambda r: r.update(zero_touch_channel=""), "zero_touch_channel"),
    ],
)
def test_invalid_rules_are_refused(rules: dict, mutate, message: str) -> None:
    broken = copy.deepcopy(rules)
    mutate(broken)
    with pytest.raises(ConfigError, match=message):
        validate_rules(broken)


def test_missing_and_unparsable_files(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_rules(tmp_path / "nope.yml")
    bad = tmp_path / "bad.yml"
    bad.write_text("window: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_rules(bad)
    empty = tmp_path / "empty.yml"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ConfigError, match="must be a mapping"):
        load_rules(empty)


def test_cli_rules_hash(rules: dict, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules-hash", "--config", str(RULES_PATH)]) == 0
    assert capsys.readouterr().out.strip() == rules_version(rules)


def test_cli_reports_invalid_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "rules.yml"
    bad.write_text("version: 1\n", encoding="utf-8")
    assert main(["validate-config", "--config", str(bad)]) == 2
    assert "missing keys" in capsys.readouterr().err


def test_generator_config_parses() -> None:
    gen = yaml.safe_load(GENERATOR_PATH.read_text(encoding="utf-8"))
    assert gen["volumes"]["opportunities"] == 250
    assert gen["ground_truth_check"]["opportunities"] == 3000
    rates = gen["data_quality"]
    assert all(0 <= value <= 1 for value in rates.values())
    weights = gen["opportunities"]["opp_type_weights"]
    assert abs(sum(weights.values()) - 1) < 1e-9
