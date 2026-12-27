"""Load, validate and fingerprint config/attribution_rules.yml.

The rules file is the single source of every touchpoint rule and model parameter
(docs/PLAN.md, "Touchpoint rules"). Validation is strict: unknown keys are refused so
that a typo cannot silently fall back to a default.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

DEFAULT_RULES_PATH = Path("config") / "attribution_rules.yml"

OPP_TYPES = ("new_business", "expansion", "renewal")
IDENTITY_METHODS = ("contact_role", "association", "account_fallback")
U_SHAPED_KEYS = ("first", "opp_creation", "middle")
W_SHAPED_KEYS = ("first", "lead_creation", "opp_creation", "middle")
WEIGHT_TOLERANCE = 1e-9
RULES_VERSION_LENGTH = 12

Validator = Callable[[str, Any], None]


class ConfigError(ValueError):
    """Raised when the rules file is missing, unparsable or invalid."""


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _bool(path: str, value: Any) -> None:
    if not isinstance(value, bool):
        raise ConfigError(f"{path} must be true or false, got {value!r}")


def _int_at_least(minimum: int) -> Validator:
    def check(path: str, value: Any) -> None:
        if not _is_int(value) or value < minimum:
            raise ConfigError(f"{path} must be an integer >= {minimum}, got {value!r}")

    return check


def _int_between(minimum: int, maximum: int) -> Validator:
    def check(path: str, value: Any) -> None:
        if not _is_int(value) or not minimum <= value <= maximum:
            raise ConfigError(
                f"{path} must be an integer between {minimum} and {maximum}, got {value!r}"
            )

    return check


def _positive_number(path: str, value: Any) -> None:
    if not _is_number(value) or not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{path} must be a number > 0, got {value!r}")


def _non_negative_number(path: str, value: Any) -> None:
    if not _is_number(value) or not math.isfinite(value) or value < 0:
        raise ConfigError(f"{path} must be a number >= 0, got {value!r}")


def _fraction_open_closed(path: str, value: Any) -> None:
    if not _is_number(value) or not 0 < value <= 1:
        raise ConfigError(f"{path} must be a number in (0, 1], got {value!r}")


def _non_empty_str(path: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path} must be a non-empty string, got {value!r}")


def _str_list(path: str, value: Any, *, allowed: tuple[str, ...] | None = None) -> None:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{path} must be a non-empty list, got {value!r}")
    for item in value:
        _non_empty_str(f"{path}[]", item)
        if allowed is not None and item not in allowed:
            raise ConfigError(f"{path} has {item!r}; allowed values: {', '.join(allowed)}")
    if len(set(value)) != len(value):
        raise ConfigError(f"{path} has duplicate entries: {value!r}")


def _list_of(allowed: tuple[str, ...] | None = None) -> Validator:
    def check(path: str, value: Any) -> None:
        _str_list(path, value, allowed=allowed)

    return check


def _weights(keys: tuple[str, ...]) -> Validator:
    def check(path: str, value: Any) -> None:
        if not isinstance(value, dict):
            raise ConfigError(f"{path} must be a mapping with keys {', '.join(keys)}")
        if set(value) != set(keys):
            raise ConfigError(
                f"{path} must have exactly the keys {', '.join(keys)}, got {', '.join(value)}"
            )
        for key in keys:
            _non_negative_number(f"{path}.{key}", value[key])
        total = sum(value[key] for key in keys)
        if abs(total - 1) > WEIGHT_TOLERANCE:
            raise ConfigError(f"{path} weights must sum to 1, got {total}")

    return check


SCHEMA: dict[str, Any] = {
    "version": _int_at_least(1),
    "scope": {
        "opp_types": _list_of(OPP_TYPES),
        "include_lost": _bool,
    },
    "window": {
        "lookback_days": _int_at_least(1),
        "include_post_opp_touches": _bool,
    },
    "identity": {
        "precedence": _list_of(IDENTITY_METHODS),
        "account_fallback_weight": _fraction_open_closed,
    },
    "touch_events": {
        "include": _list_of(),
        "exclude": _list_of(),
        "scanner_click_seconds": _int_at_least(0),
    },
    "dedupe": {
        "same_campaign_hours": _non_negative_number,
        "max_touches_per_contact_campaign": _int_at_least(1),
    },
    "models": {
        "time_decay_half_life_days": _positive_number,
        "u_shaped": _weights(U_SHAPED_KEYS),
        "w_shaped": _weights(W_SHAPED_KEYS),
        "markov_order": _int_at_least(1),
        "shapley_max_channels": _int_between(1, 20),
    },
    "zero_touch_channel": _non_empty_str,
}


def _check(schema: dict[str, Any], data: Any, prefix: str) -> None:
    where = prefix or "rules file"
    if not isinstance(data, dict):
        raise ConfigError(f"{where} must be a mapping, got {type(data).__name__}")
    unknown = sorted(set(data) - set(schema))
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(map(str, unknown))}")
    missing = [key for key in schema if key not in data]
    if missing:
        raise ConfigError(f"{where} is missing keys: {', '.join(missing)}")
    for key, rule in schema.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(rule, dict):
            _check(rule, data[key], path)
        else:
            rule(path, data[key])


def validate_rules(rules: Any) -> dict[str, Any]:
    """Validate a parsed rules mapping and return it unchanged."""
    _check(SCHEMA, rules, "")
    overlap = set(rules["touch_events"]["include"]) & set(rules["touch_events"]["exclude"])
    if overlap:
        raise ConfigError(
            f"touch_events.include and touch_events.exclude overlap: {', '.join(sorted(overlap))}"
        )
    return rules


def load_rules(path: Path | str = DEFAULT_RULES_PATH) -> dict[str, Any]:
    """Read, parse and validate the rules file."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"rules file not found: {path}") from exc
    try:
        rules = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"rules file {path} is not valid YAML: {exc}") from exc
    return validate_rules(rules)


def rules_version(rules: dict[str, Any]) -> str:
    """Fingerprint of the parsed rules: independent of key order, comments and formatting."""
    canonical = json.dumps(rules, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:RULES_VERSION_LENGTH]
