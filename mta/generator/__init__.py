"""Seeded synthetic B2B dataset with a planted ground truth.

`generate(settings, out_dir)` writes canonical-shaped CSVs (dbt derives channels and the
contract's computed columns) plus ground_truth.json. Same settings -> byte-identical files.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from faker import Faker

from mta.generator.outcomes import draw_outcomes
from mta.generator.settings import CHANNELS, GeneratorSettings, load_settings
from mta.generator.touches import (
    HOUR,
    add_duplicates,
    add_internal_touches,
    assign_leads,
    build_base_touches,
    remove_zero_touch_deals,
)
from mta.generator.world import DAY, build_world, campaign_name
from mta.generator.writer import day, flag, money, text, ts, write_csv, write_json

__all__ = ["OUTPUT_FILES", "generate", "load_settings"]

OUTPUT_FILES = {
    "accounts": ("account_id", "domain", "name", "industry", "employee_band"),
    "contacts": ("contact_id", "account_id", "email", "created_at", "became_lead_at"),
    "leads": ("lead_id", "email", "converted_contact_id", "created_at"),
    "campaigns": ("campaign_id", "name", "source_type", "start_date", "cost_usd"),
    "touches": (
        "touch_id",
        "contact_id",
        "lead_id",
        "campaign_id",
        "touch_event",
        "touch_at",
        "sent_at",
        "utm_source",
        "utm_medium",
        "utm_campaign",
    ),
    "opportunities": (
        "opp_id",
        "account_id",
        "opp_type",
        "amount_usd",
        "created_at",
        "closed_at",
        "is_closed",
        "is_won",
    ),
    "opp_contacts": ("opp_id", "contact_id", "is_primary"),
}


def generate(settings: GeneratorSettings, out_dir: Path | str) -> dict[str, Any]:
    """Build the dataset, write it to out_dir and return the ground-truth summary."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(settings.seed)
    fake = Faker("en_US")
    fake.seed_instance(settings.seed)

    world = build_world(settings, rng, fake)
    total = settings.target_touches
    n_duplicates = round(settings.dq["duplicate_touches_24h"] * total)
    n_internal = round(settings.dq["internal_domain_touches"] * total)

    touches = build_base_touches(settings, rng, world, total - n_duplicates - n_internal)
    intercept = draw_outcomes(settings, rng, world.opportunities)
    touches, zero_touch_ids, refilled = remove_zero_touch_deals(settings, rng, world, touches)
    leads, lead_counts = assign_leads(settings, rng, world, touches, total)
    touches.extend(add_duplicates(rng, touches, n_duplicates))
    touches.extend(add_internal_touches(settings, rng, world, n_internal))

    touches.sort(
        key=lambda t: (
            t.touch_at,
            t.contact_id or "",
            t.lead_id or "",
            t.campaign_id or "",
            t.touch_event,
        )
    )
    touch_ids = [f"syn_tch_{i:06d}" for i in range(1, len(touches) + 1)]

    first_touch: dict[str, int] = {}
    first_lead_touch: dict[str, int] = {}
    first_campaign_touch: dict[str, int] = {}
    for t in touches:
        if t.contact_id is not None:
            first_touch.setdefault(t.contact_id, t.touch_at)
        if t.lead_id is not None:
            first_lead_touch.setdefault(t.lead_id, t.touch_at)
        if t.campaign_id is not None:
            first_campaign_touch.setdefault(t.campaign_id, t.touch_at)

    committee = {cid for o in world.opportunities for cid in o.committee}
    for contact in world.contacts:
        first = first_touch.get(contact.contact_id)
        if first is None:
            contact.created_at = int(rng.integers(world.history_start, world.as_of))
        else:
            contact.created_at = first - int(rng.integers(DAY, 45 * DAY))
            if contact.contact_id in committee and rng.random() < settings.became_lead_share:
                contact.became_lead_at = first + int(rng.integers(HOUR, 3 * DAY))
    for lead in leads:
        first = first_lead_touch[lead.lead_id]
        lead.created_at = first - int(rng.integers(0, 2 * DAY))
    for campaign in world.campaigns:
        start = first_campaign_touch.get(campaign.campaign_id)
        if start is None:
            start = int(rng.integers(world.history_start, world.as_of))
        campaign.start_date = start - start % DAY
        campaign.name = campaign_name(campaign, campaign.start_date)

    rows = _rows(world, leads, touches, touch_ids)
    counts = {
        name: write_csv(out / f"{name}.csv", OUTPUT_FILES[name], rows[name])
        for name in OUTPUT_FILES
    }

    summary = _summary(
        settings, world, intercept, zero_touch_ids, refilled, lead_counts, touches, counts
    )
    write_json(out / "ground_truth.json", summary)
    return summary


def _rows(world, leads, touches, touch_ids) -> dict[str, list[list[str]]]:
    accounts = [
        [a.account_id, a.website, a.name, a.industry, a.employee_band] for a in world.accounts
    ]
    contacts = [
        [c.contact_id, text(c.record_account_id), c.email, ts(c.created_at), ts(c.became_lead_at)]
        for c in world.contacts
    ]
    lead_rows = [
        [lead.lead_id, lead.email, text(lead.converted_contact_id), ts(lead.created_at)]
        for lead in leads
    ]
    campaigns = [
        [c.campaign_id, c.name, c.source_type, day(c.start_date), money(c.cost_usd)]
        for c in world.campaigns
    ]
    touch_rows = [
        [
            tid,
            text(t.contact_id),
            text(t.lead_id),
            text(t.campaign_id),
            t.touch_event,
            ts(t.touch_at),
            ts(t.sent_at),
            text(t.utm_source),
            text(t.utm_medium),
            text(t.utm_campaign),
        ]
        for tid, t in zip(touch_ids, touches, strict=True)
    ]
    opportunities = [
        [
            o.opp_id,
            o.account_id,
            o.opp_type,
            money(o.amount_usd),
            ts(o.created_at),
            ts(o.closed_at),
            flag(True),
            flag(o.is_won),
        ]
        for o in world.opportunities
    ]
    opp_contacts = [
        [o.opp_id, cid, flag(i == 0)]
        for o in world.opportunities
        if o.has_roles
        for i, cid in enumerate(o.committee)
    ]
    return {
        "accounts": accounts,
        "contacts": contacts,
        "leads": lead_rows,
        "campaigns": campaigns,
        "touches": touch_rows,
        "opportunities": opportunities,
        "opp_contacts": opp_contacts,
    }


def _summary(
    settings, world, intercept, zero_touch_ids, refilled, lead_counts, touches, counts
) -> dict[str, Any]:
    opps = world.opportunities
    won = [o for o in opps if o.is_won]
    by_kind: dict[str, int] = defaultdict(int)
    for t in touches:
        by_kind[t.kind] += 1
    exposure = {c: sum(c in o.exposure for o in opps) for c in CHANNELS}
    won_with = {c: sum(c in o.exposure for o in won) for c in CHANNELS}
    return {
        "seed": settings.seed,
        "as_of": settings.as_of.date().isoformat(),
        "win_model": "logit(p) = intercept + sum(ln(lift_c) * exposed_c)",
        "intercept": round(intercept, 10),
        "channel_lift": dict(settings.channel_lift),
        "lift_ranking": sorted(CHANNELS, key=lambda c: -settings.channel_lift[c]),
        "opportunities": len(opps),
        "opportunities_won": len(won),
        "realized_win_rate": round(len(won) / len(opps), 6),
        "exposed_opportunities": exposure,
        "exposed_won_opportunities": won_with,
        "row_counts": counts,
        "touches_by_kind": dict(sorted(by_kind.items())),
        "planted": {
            "opps_without_contact_roles": sum(not o.has_roles for o in opps),
            "opps_alt_email_domain": sum(o.alt_email_domain for o in opps),
            "contacts_missing_account": sum(c.record_account_id is None for c in world.contacts),
            "internal_contacts": len(world.internal_contacts),
            "internal_touches": by_kind["internal"],
            "duplicate_touches": by_kind["duplicate"],
            "zero_touch_won_opp_ids": zero_touch_ids,
            "zero_touch_removed_touches": refilled,
            "lead_touches": lead_counts,
            "unmapped_campaign_ids": [c.campaign_id for c in world.campaigns if c.is_unmapped],
            "scanner_clicks": sum(
                t.touch_event == "clicked"
                and t.sent_at is not None
                and t.touch_at - t.sent_at < settings.scanner_click_seconds
                for t in touches
            ),
        },
    }
