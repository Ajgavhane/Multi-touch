"""Load and validate config/generator.yml into typed, immutable settings."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

DEFAULT_GENERATOR_PATH = Path("config") / "generator.yml"

CHANNELS = (
    "paid_ad",
    "webinar",
    "cold_email",
    "event",
    "content",
    "organic",
    "referral_partner",
    "sales_outreach",
)
CAMPAIGN_CHANNELS = tuple(c for c in CHANNELS if c != "organic")
OPP_TYPES = ("new_business", "expansion", "renewal")
EMPLOYEE_BANDS = ("1-50", "51-200", "201-1000", "1001-5000", "5000+")
# Events the default rules count (config/attribution_rules.yml touch_events.include).
ENGAGED_EVENTS = (
    "attended",
    "replied",
    "clicked",
    "form_submit",
    "booth_scan",
    "meeting_held",
    "partner_registered",
)
KNOWN_EVENTS = ENGAGED_EVENTS + ("registered", "delivered", "opened", "call_attempted")
MIN_SPARE_ACCOUNTS = 50
WEIGHT_TOLERANCE = 1e-9


class GeneratorConfigError(ValueError):
    """Raised when generator.yml is missing, unparsable or invalid."""


@dataclass(frozen=True)
class GeneratorSettings:
    seed: int
    as_of: datetime
    history_months: int
    accounts: int
    opportunities: int
    campaigns: int
    contacts_per_opp_account: tuple[int, int]
    contacts_per_other_account: tuple[int, int]
    target_touches: int
    base_win_rate: float
    amount_median_usd: float
    amount_sigma: float
    amount_cap_usd: float
    cycle_days: tuple[int, int]
    opp_type_weights: dict[str, float]
    employee_band_weights: dict[str, float]
    industries: tuple[str, ...]
    website_with_scheme_share: float
    roles: tuple[str, ...]
    became_lead_share: float
    campaigns_per_channel: dict[str, int]
    campaign_source_types: dict[str, tuple[str, ...]]
    unmapped_campaign_types: tuple[str, ...]
    channel_lift: dict[str, float]
    channel_exposure: dict[str, float]
    channel_intensity: dict[str, float]
    event_mix: dict[str, dict[str, float]]
    pre_opp_days: int
    background_share: float
    out_of_window_share: float
    scanner_click_share: float
    scanner_click_seconds: int
    campaign_cost_usd: dict[str, tuple[float, float]]
    internal_domain: str
    dq: dict[str, float]
    ground_truth_seed: int
    ground_truth_opportunities: int


DQ_KEYS = (
    "opps_without_contact_roles",
    "no_role_alt_email_domain_share",
    "contacts_missing_account",
    "touches_on_unconverted_leads",
    "unconverted_leads_matchable_by_email",
    "touches_on_converted_leads",
    "won_deals_zero_touch",
    "duplicate_touches_24h",
    "internal_domain_touches",
    "unmapped_campaign_types",
)

TOP_LEVEL_KEYS = (
    "seed",
    "as_of",
    "history_months",
    "volumes",
    "opportunities",
    "accounts",
    "contacts",
    "campaigns_per_channel",
    "campaign_source_types",
    "unmapped_campaign_types",
    "channel_lift",
    "channel_exposure",
    "channel_intensity",
    "event_mix",
    "touches",
    "campaign_cost_usd",
    "internal_domain",
    "data_quality",
    "ground_truth_check",
)


def _section(data: Any, path: str, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise GeneratorConfigError(f"{path or 'generator config'} must be a mapping")
    unknown = sorted(set(map(str, data)) - set(keys))
    if unknown:
        raise GeneratorConfigError(f"{path or 'generator config'} has unknown keys: {unknown}")
    missing = [k for k in keys if k not in data]
    if missing:
        raise GeneratorConfigError(f"{path or 'generator config'} is missing keys: {missing}")
    return data


def _int(value: Any, path: str, minimum: int = 0) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise GeneratorConfigError(f"{path} must be an integer >= {minimum}, got {value!r}")
    return value


def _num(value: Any, path: str, minimum: float = 0.0, exclusive: bool = False) -> float:
    ok = isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
    if not ok or value < minimum or (exclusive and value == minimum):
        op = ">" if exclusive else ">="
        raise GeneratorConfigError(f"{path} must be a number {op} {minimum}, got {value!r}")
    return float(value)


def _fraction(value: Any, path: str) -> float:
    number = _num(value, path)
    if number > 1:
        raise GeneratorConfigError(f"{path} must be between 0 and 1, got {value!r}")
    return number


def _int_range(value: Any, path: str, minimum: int = 0) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) != 2:
        raise GeneratorConfigError(f"{path} must be a [low, high] pair, got {value!r}")
    low, high = (_int(v, f"{path}[]", minimum) for v in value)
    if low > high:
        raise GeneratorConfigError(f"{path} low must be <= high, got {value!r}")
    return low, high


def _num_range(value: Any, path: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise GeneratorConfigError(f"{path} must be a [low, high] pair, got {value!r}")
    low, high = (_num(v, f"{path}[]") for v in value)
    if low > high:
        raise GeneratorConfigError(f"{path} low must be <= high, got {value!r}")
    return low, high


def _str_list(value: Any, path: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise GeneratorConfigError(f"{path} must be a non-empty list")
    if not all(isinstance(v, str) and v.strip() for v in value):
        raise GeneratorConfigError(f"{path} must contain non-empty strings")
    if len(set(value)) != len(value):
        raise GeneratorConfigError(f"{path} has duplicates")
    return tuple(value)


def _weights(value: Any, path: str, keys: tuple[str, ...]) -> dict[str, float]:
    data = _section(value, path, keys)
    weights = {k: _num(data[k], f"{path}.{k}") for k in keys}
    total = sum(weights.values())
    if abs(total - 1) > WEIGHT_TOLERANCE:
        raise GeneratorConfigError(f"{path} must sum to 1, got {total}")
    return weights


def _per_channel(value: Any, path: str, channels: tuple[str, ...], parse) -> dict[str, Any]:
    data = _section(value, path, channels)
    return {c: parse(data[c], f"{path}.{c}") for c in channels}


def _event_mix(value: Any) -> dict[str, dict[str, float]]:
    data = _section(value, "event_mix", CHANNELS)
    mix: dict[str, dict[str, float]] = {}
    for channel in CHANNELS:
        path = f"event_mix.{channel}"
        events = data[channel]
        if not isinstance(events, dict) or not events:
            raise GeneratorConfigError(f"{path} must be a non-empty mapping of event -> weight")
        unknown = sorted(set(events) - set(KNOWN_EVENTS))
        if unknown:
            raise GeneratorConfigError(f"{path} has unknown events: {unknown}")
        weights = {e: _num(w, f"{path}.{e}") for e, w in events.items()}
        if abs(sum(weights.values()) - 1) > WEIGHT_TOLERANCE:
            raise GeneratorConfigError(f"{path} must sum to 1")
        if not any(e in ENGAGED_EVENTS and e != "clicked" for e in weights):
            raise GeneratorConfigError(f"{path} needs an engaged event other than clicked")
        mix[channel] = weights
    return mix


def parse_settings(raw: Any) -> GeneratorSettings:
    data = _section(raw, "", TOP_LEVEL_KEYS)

    as_of_raw = data["as_of"]
    try:
        as_of_date = as_of_raw if isinstance(as_of_raw, date) else date.fromisoformat(as_of_raw)
    except (TypeError, ValueError) as exc:
        raise GeneratorConfigError(f"as_of must be an ISO date, got {as_of_raw!r}") from exc
    as_of = datetime(as_of_date.year, as_of_date.month, as_of_date.day, tzinfo=UTC)

    vol = _section(
        data["volumes"],
        "volumes",
        (
            "accounts",
            "opportunities",
            "campaigns",
            "contacts_per_opp_account",
            "contacts_per_other_account",
            "target_touches_before_dedupe",
        ),
    )
    opps = _section(
        data["opportunities"],
        "opportunities",
        (
            "base_win_rate",
            "amount_lognormal_median_usd",
            "amount_lognormal_sigma",
            "amount_cap_usd",
            "cycle_days",
            "opp_type_weights",
        ),
    )
    acc = _section(
        data["accounts"],
        "accounts",
        ("employee_band_weights", "industries", "website_with_scheme_share"),
    )
    con = _section(data["contacts"], "contacts", ("roles", "became_lead_share"))
    tch = _section(
        data["touches"],
        "touches",
        (
            "pre_opp_days",
            "background_share",
            "out_of_window_share",
            "scanner_click_share",
            "scanner_click_seconds",
        ),
    )
    dq_raw = _section(data["data_quality"], "data_quality", DQ_KEYS)
    gt = _section(data["ground_truth_check"], "ground_truth_check", ("seed", "opportunities"))

    history_months = _int(data["history_months"], "history_months", 1)
    accounts = _int(vol["accounts"], "volumes.accounts", 1)
    opportunities = _int(vol["opportunities"], "volumes.opportunities", 1)
    if accounts < opportunities + MIN_SPARE_ACCOUNTS:
        raise GeneratorConfigError(
            f"volumes.accounts must be >= volumes.opportunities + {MIN_SPARE_ACCOUNTS}"
        )
    campaigns = _int(vol["campaigns"], "volumes.campaigns", 1)
    per_channel = _per_channel(
        data["campaigns_per_channel"],
        "campaigns_per_channel",
        CAMPAIGN_CHANNELS,
        lambda v, p: _int(v, p, 1),
    )
    if sum(per_channel.values()) != campaigns:
        raise GeneratorConfigError("campaigns_per_channel must sum to volumes.campaigns")

    cycle = _int_range(opps["cycle_days"], "opportunities.cycle_days", 1)
    if cycle[1] >= history_months * 30:
        raise GeneratorConfigError("opportunities.cycle_days must fit inside history_months")

    roles = _str_list(con["roles"], "contacts.roles")
    committee = _int_range(vol["contacts_per_opp_account"], "volumes.contacts_per_opp_account", 1)
    if committee[0] < 2:
        raise GeneratorConfigError("volumes.contacts_per_opp_account must start at 2 or more")

    internal_domain = data["internal_domain"]
    if not isinstance(internal_domain, str) or "." not in internal_domain:
        raise GeneratorConfigError("internal_domain must be a domain name")

    return GeneratorSettings(
        seed=_int(data["seed"], "seed"),
        as_of=as_of,
        history_months=history_months,
        accounts=accounts,
        opportunities=opportunities,
        campaigns=campaigns,
        contacts_per_opp_account=committee,
        contacts_per_other_account=_int_range(
            vol["contacts_per_other_account"], "volumes.contacts_per_other_account", 1
        ),
        target_touches=_int(
            vol["target_touches_before_dedupe"], "volumes.target_touches_before_dedupe", 1
        ),
        base_win_rate=_fraction(opps["base_win_rate"], "opportunities.base_win_rate"),
        amount_median_usd=_num(
            opps["amount_lognormal_median_usd"],
            "opportunities.amount_lognormal_median_usd",
            0,
            True,
        ),
        amount_sigma=_num(opps["amount_lognormal_sigma"], "opportunities.amount_lognormal_sigma"),
        amount_cap_usd=_num(opps["amount_cap_usd"], "opportunities.amount_cap_usd", 0, True),
        cycle_days=cycle,
        opp_type_weights=_weights(
            opps["opp_type_weights"], "opportunities.opp_type_weights", OPP_TYPES
        ),
        employee_band_weights=_weights(
            acc["employee_band_weights"], "accounts.employee_band_weights", EMPLOYEE_BANDS
        ),
        industries=_str_list(acc["industries"], "accounts.industries"),
        website_with_scheme_share=_fraction(
            acc["website_with_scheme_share"], "accounts.website_with_scheme_share"
        ),
        roles=roles,
        became_lead_share=_fraction(con["became_lead_share"], "contacts.became_lead_share"),
        campaigns_per_channel=per_channel,
        campaign_source_types=_per_channel(
            data["campaign_source_types"], "campaign_source_types", CAMPAIGN_CHANNELS, _str_list
        ),
        unmapped_campaign_types=_str_list(
            data["unmapped_campaign_types"], "unmapped_campaign_types"
        ),
        channel_lift=_per_channel(
            data["channel_lift"], "channel_lift", CHANNELS, lambda v, p: _num(v, p, 0, True)
        ),
        channel_exposure=_per_channel(
            data["channel_exposure"], "channel_exposure", CHANNELS, _fraction
        ),
        channel_intensity=_per_channel(
            data["channel_intensity"],
            "channel_intensity",
            CHANNELS,
            lambda v, p: _num(v, p, 0, True),
        ),
        event_mix=_event_mix(data["event_mix"]),
        pre_opp_days=_int(tch["pre_opp_days"], "touches.pre_opp_days", 0),
        background_share=_fraction(tch["background_share"], "touches.background_share"),
        out_of_window_share=_fraction(tch["out_of_window_share"], "touches.out_of_window_share"),
        scanner_click_share=_fraction(tch["scanner_click_share"], "touches.scanner_click_share"),
        scanner_click_seconds=_int(
            tch["scanner_click_seconds"], "touches.scanner_click_seconds", 2
        ),
        campaign_cost_usd=_per_channel(
            data["campaign_cost_usd"], "campaign_cost_usd", CAMPAIGN_CHANNELS, _num_range
        ),
        internal_domain=internal_domain.lower(),
        dq={k: _fraction(dq_raw[k], f"data_quality.{k}") for k in DQ_KEYS},
        ground_truth_seed=_int(gt["seed"], "ground_truth_check.seed"),
        ground_truth_opportunities=_int(gt["opportunities"], "ground_truth_check.opportunities", 1),
    )


def load_settings(path: Path | str = DEFAULT_GENERATOR_PATH) -> GeneratorSettings:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GeneratorConfigError(f"generator config not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise GeneratorConfigError(f"generator config {path} is not valid YAML: {exc}") from exc
    return parse_settings(raw)
