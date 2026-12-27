"""Touch timeline, noise events and planted data-quality problems."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from mta.generator.settings import CHANNELS, ENGAGED_EVENTS, GeneratorSettings
from mta.generator.world import DAY, Contact, Opportunity, World

HOUR = 3_600
OUT_OF_WINDOW_BEFORE_DAYS = (200, 330)  # well past the default 180-day lookback
OUT_OF_WINDOW_AFTER_DAYS = (1, 60)
PAID_MEDIUMS = (("cpc", "google"), ("paid_social", "linkedin"), ("display", "programmatic"))
ORGANIC_MEDIUMS = ((None, None), ("organic", "google"), ("direct", None))


@dataclass(slots=True)
class Touch:
    contact_id: str | None
    lead_id: str | None
    campaign_id: str | None
    channel: str  # planted channel; dbt derives its own from campaign type / UTM
    touch_event: str
    touch_at: int
    sent_at: int | None
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None
    opp_id: str | None  # generation context only
    kind: str  # window | out_of_window | background | duplicate | internal


@dataclass(slots=True)
class Lead:
    lead_id: str
    email: str
    converted_contact_id: str | None
    kind: str  # converted | unconverted_matchable | unconverted_unmatchable
    created_at: int | None = None


def _pick(rng: np.random.Generator, items: list):
    return items[int(rng.integers(len(items)))]


def _event(rng: np.random.Generator, mix: dict[str, float], engaged_only: bool) -> str:
    events = list(mix)
    if engaged_only:
        events = [e for e in events if e in ENGAGED_EVENTS and e != "clicked"]
    weights = np.array([mix[e] for e in events])
    return events[int(rng.choice(len(events), p=weights / weights.sum()))]


def make_touch(
    settings: GeneratorSettings,
    rng: np.random.Generator,
    world: World,
    *,
    contact_id: str,
    channel: str,
    touch_at: int,
    engaged_only: bool,
    opp_id: str | None,
    kind: str,
) -> Touch:
    event = _event(rng, settings.event_mix[channel], engaged_only)
    campaign = None if channel == "organic" else _pick(rng, world.campaigns_by_channel[channel])
    sent_at = utm_source = utm_medium = utm_campaign = None
    if channel == "cold_email":
        scanner = settings.scanner_click_seconds
        if event == "clicked":
            if rng.random() < settings.scanner_click_share:
                delay = int(rng.integers(1, scanner))
            else:
                delay = int(rng.integers(scanner + 60, 3 * DAY))
        elif event == "replied":
            delay = int(rng.integers(HOUR, 4 * DAY))
        elif event == "opened":
            delay = int(rng.integers(60, 2 * DAY))
        else:
            delay = int(rng.integers(0, 6))
        sent_at = touch_at - delay
        utm_source, utm_medium = "sequencer", "email"
    elif channel == "paid_ad":
        utm_medium, utm_source = _pick(rng, list(PAID_MEDIUMS))
    elif channel == "organic":
        utm_medium, utm_source = _pick(rng, list(ORGANIC_MEDIUMS))
    if campaign is not None and utm_medium is not None:
        utm_campaign = campaign.campaign_id.replace("syn_cmp_", "cmp-")
    return Touch(
        contact_id=contact_id,
        lead_id=None,
        campaign_id=campaign.campaign_id if campaign else None,
        channel=channel,
        touch_event=event,
        touch_at=touch_at,
        sent_at=sent_at,
        utm_source=utm_source,
        utm_medium=utm_medium,
        utm_campaign=utm_campaign,
        opp_id=opp_id,
        kind=kind,
    )


def _window_time(settings: GeneratorSettings, rng: np.random.Generator, opp: Opportunity) -> int:
    start = opp.created_at - settings.pre_opp_days * DAY
    return int(rng.integers(start, opp.closed_at + 1))


def _exposure_weights(settings: GeneratorSettings) -> dict[str, float]:
    return {c: settings.channel_exposure[c] for c in CHANNELS}


def _background_touches(
    settings: GeneratorSettings, rng: np.random.Generator, world: World, n: int
) -> list[Touch]:
    pool = [
        c
        for a in world.accounts
        if not a.has_opportunity
        for c in world.contacts_by_account[a.account_id]
    ]
    weights = _exposure_weights(settings)
    channels = list(weights)
    probs = np.array([weights[c] for c in channels])
    touches = []
    for _ in range(n):
        channel = channels[int(rng.choice(len(channels), p=probs / probs.sum()))]
        touches.append(
            make_touch(
                settings,
                rng,
                world,
                contact_id=_pick(rng, pool).contact_id,
                channel=channel,
                touch_at=int(rng.integers(world.history_start, world.as_of)),
                engaged_only=False,
                opp_id=None,
                kind="background",
            )
        )
    return touches


def build_base_touches(
    settings: GeneratorSettings, rng: np.random.Generator, world: World, n_base: int
) -> list[Touch]:
    n_background = round(n_base * settings.background_share)
    n_outside = round(n_base * settings.out_of_window_share)
    n_window = n_base - n_background - n_outside

    slots = [(opp, channel) for opp in world.opportunities for channel in opp.exposure]
    if n_window < len(slots):
        raise ValueError(
            f"target_touches_before_dedupe is too small: {n_window} in-window touches "
            f"for {len(slots)} exposed (opportunity, channel) slots"
        )
    intensity = np.array([settings.channel_intensity[c] for _, c in slots])
    extra = rng.multinomial(n_window - len(slots), intensity / intensity.sum())

    touches: list[Touch] = []
    for (opp, channel), n_extra in zip(slots, extra, strict=True):
        for k in range(1 + int(n_extra)):
            touches.append(
                make_touch(
                    settings,
                    rng,
                    world,
                    contact_id=_pick(rng, opp.committee),
                    channel=channel,
                    touch_at=_window_time(settings, rng, opp),
                    engaged_only=k == 0,  # every exposed channel gets one countable touch
                    opp_id=opp.opp_id,
                    kind="window",
                )
            )

    for _ in range(n_outside):
        opp = _pick(rng, world.opportunities)
        if rng.random() < 0.5 or opp.closed_at + OUT_OF_WINDOW_AFTER_DAYS[1] * DAY > world.as_of:
            days = int(rng.integers(*OUT_OF_WINDOW_BEFORE_DAYS))
            touch_at = opp.created_at - days * DAY
        else:
            days = int(rng.integers(*OUT_OF_WINDOW_AFTER_DAYS))
            touch_at = opp.closed_at + days * DAY
        touches.append(
            make_touch(
                settings,
                rng,
                world,
                contact_id=_pick(rng, opp.committee),
                channel=_pick(rng, opp.exposure),
                touch_at=touch_at,
                engaged_only=False,
                opp_id=opp.opp_id,
                kind="out_of_window",
            )
        )

    touches.extend(_background_touches(settings, rng, world, n_background))
    return touches


def remove_zero_touch_deals(
    settings: GeneratorSettings, rng: np.random.Generator, world: World, touches: list[Touch]
) -> tuple[list[Touch], list[str], int]:
    """Drop every in-window touch of a share of won new-business deals; refill the count."""
    won = [o for o in world.opportunities if o.is_won and o.opp_type == "new_business"]
    if not won:
        return touches, [], 0
    k = max(1, round(settings.dq["won_deals_zero_touch"] * len(won)))
    chosen = {won[int(i)].opp_id for i in sorted(rng.choice(len(won), k, replace=False))}
    kept = [t for t in touches if not (t.kind == "window" and t.opp_id in chosen)]
    removed = len(touches) - len(kept)
    kept.extend(_background_touches(settings, rng, world, removed))
    return kept, sorted(chosen), removed


def assign_leads(
    settings: GeneratorSettings,
    rng: np.random.Generator,
    world: World,
    touches: list[Touch],
    target_total: int,
) -> tuple[list[Lead], dict[str, int]]:
    """Move a share of touches from contacts onto leads (converted or not)."""
    contacts = {c.contact_id: c for c in world.contacts}
    used_emails = {c.email for c in world.contacts}
    candidates = [
        i
        for i, t in enumerate(touches)
        if t.contact_id is not None and not contacts[t.contact_id].is_internal
    ]
    n_unconverted = round(settings.dq["touches_on_unconverted_leads"] * target_total)
    n_converted = round(settings.dq["touches_on_converted_leads"] * target_total)
    picked = rng.choice(len(candidates), n_unconverted + n_converted, replace=False)
    unconverted_idx = [candidates[int(i)] for i in picked[:n_unconverted]]
    converted_idx = [candidates[int(i)] for i in picked[n_unconverted:]]

    leads: dict[tuple[str, str], Lead] = {}
    matchable_by_contact: dict[str, bool] = {}
    assignments: list[tuple[int, Lead]] = []
    counts = {"converted": 0, "unconverted_matchable": 0, "unconverted_unmatchable": 0}

    def lead_for(contact: Contact, kind: str) -> Lead:
        key = (contact.contact_id, kind)
        if key not in leads:
            if kind == "unconverted_unmatchable":
                local, domain = contact.email.split("@")
                n = 2
                email = f"{local}.lead@{domain}"
                while email in used_emails:
                    email = f"{local}.lead{n}@{domain}"
                    n += 1
                used_emails.add(email)
            else:
                email = contact.email
            leads[key] = Lead(
                lead_id="",
                email=email,
                converted_contact_id=contact.contact_id if kind == "converted" else None,
                kind=kind,
            )
        return leads[key]

    for i in sorted(unconverted_idx):
        contact = contacts[touches[i].contact_id]
        if contact.contact_id not in matchable_by_contact:
            share = settings.dq["unconverted_leads_matchable_by_email"]
            matchable_by_contact[contact.contact_id] = bool(rng.random() < share)
        kind = (
            "unconverted_matchable"
            if matchable_by_contact[contact.contact_id]
            else "unconverted_unmatchable"
        )
        assignments.append((i, lead_for(contact, kind)))
        counts[kind] += 1
    for i in sorted(converted_idx):
        assignments.append((i, lead_for(contacts[touches[i].contact_id], "converted")))
        counts["converted"] += 1

    ordered = sorted(leads.values(), key=lambda lead: (lead.email, lead.kind))
    for n, lead in enumerate(ordered, start=1):
        lead.lead_id = f"syn_lead_{n:05d}"
    for i, lead in assignments:
        touches[i].contact_id = None
        touches[i].lead_id = lead.lead_id
    return ordered, counts


def add_duplicates(rng: np.random.Generator, touches: list[Touch], n: int) -> list[Touch]:
    """Copies of engaged touches within 24 hours of the original (same person and campaign)."""
    sources = [
        t
        for t in touches
        if t.kind == "window" and t.touch_event in ENGAGED_EVENTS and t.touch_event != "clicked"
    ]
    copies = []
    for i in rng.choice(len(sources), n, replace=len(sources) < n):
        original = sources[int(i)]
        shift = int(rng.integers(60, 23 * HOUR))
        copies.append(
            replace(
                original,
                touch_at=original.touch_at + shift,
                sent_at=None if original.sent_at is None else original.sent_at + shift,
                kind="duplicate",
            )
        )
    return copies


def add_internal_touches(
    settings: GeneratorSettings,
    rng: np.random.Generator,
    world: World,
    n: int,
) -> list[Touch]:
    """Engaged, in-window touches by employees / test contacts on deal accounts."""
    opp_by_account = {o.account_id: o for o in world.opportunities}
    touches = []
    for _ in range(n):
        contact = _pick(rng, world.internal_contacts)
        opp = opp_by_account[contact.account_id]
        touches.append(
            make_touch(
                settings,
                rng,
                world,
                contact_id=contact.contact_id,
                channel=_pick(rng, opp.exposure),
                touch_at=_window_time(settings, rng, opp),
                engaged_only=True,
                opp_id=opp.opp_id,
                kind="internal",
            )
        )
    return touches
