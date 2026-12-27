"""Accounts, contacts, campaigns and opportunities for the synthetic dataset.

Times are integer seconds since the Unix epoch (UTC) throughout the generator.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
from faker import Faker

from mta.generator.settings import (
    CAMPAIGN_CHANNELS,
    CHANNELS,
    EMPLOYEE_BANDS,
    OPP_TYPES,
    GeneratorSettings,
)

DAY = 86_400
TLDS = ("com", "io", "co", "net")
COMPANY_SUFFIXES = re.compile(
    r"\b(inc|llc|ltd|plc|group|and sons|and|sons|co|corp|corporation|company)\b"
)
TOPICS = (
    "Procurement AI",
    "Spend Visibility",
    "Supplier Risk",
    "Contract Intelligence",
    "Sourcing Automation",
    "Invoice Matching",
    "Category Strategy",
    "Tail Spend",
)
CHANNEL_LABELS = {
    "paid_ad": "Paid Campaign",
    "webinar": "Webinar",
    "cold_email": "Email Sequence",
    "event": "Conference",
    "content": "Ebook",
    "referral_partner": "Partner Program",
    "sales_outreach": "Outbound Play",
}


@dataclass(slots=True)
class Account:
    account_id: str
    name: str
    domain: str
    website: str
    industry: str
    employee_band: str
    has_opportunity: bool = False


@dataclass(slots=True)
class Contact:
    contact_id: str
    account_id: str
    email: str
    role: str | None
    is_internal: bool = False
    record_account_id: str | None = None  # what the CRM stores; None means "missing"
    created_at: int | None = None
    became_lead_at: int | None = None


@dataclass(slots=True)
class Campaign:
    campaign_id: str
    channel: str
    source_type: str
    topic: str
    cost_usd: float
    is_unmapped: bool = False
    start_date: int | None = None
    name: str = ""


@dataclass(slots=True)
class Opportunity:
    opp_id: str
    account_id: str
    opp_type: str
    amount_usd: float
    created_at: int
    closed_at: int
    has_roles: bool
    alt_email_domain: bool
    committee: list[str] = field(default_factory=list)
    exposure: list[str] = field(default_factory=list)
    win_probability: float = 0.0
    is_won: bool = False


@dataclass(slots=True)
class World:
    accounts: list[Account]
    contacts: list[Contact]
    campaigns: list[Campaign]
    opportunities: list[Opportunity]
    campaigns_by_channel: dict[str, list[Campaign]]
    contacts_by_account: dict[str, list[Contact]]
    internal_contacts: list[Contact]
    history_start: int
    as_of: int


def _slug(name: str) -> str:
    base = COMPANY_SUFFIXES.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9]+", "", base) or "company"


def _ascii_name(value: str) -> str:
    return re.sub(r"[^a-z]", "", value.lower()) or "x"


def _weighted_choice(rng: np.random.Generator, weights: dict[str, float]) -> str:
    keys = list(weights)
    probs = np.array([weights[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=probs / probs.sum()))]


def _unique_email(local: str, domain: str, used: set[str]) -> str:
    email = f"{local}@{domain}"
    n = 2
    while email in used:
        email = f"{local}{n}@{domain}"
        n += 1
    used.add(email)
    return email


def build_world(settings: GeneratorSettings, rng: np.random.Generator, fake: Faker) -> World:
    as_of = int(settings.as_of.timestamp())
    history_start = as_of - round(settings.history_months * 365 / 12) * DAY

    accounts = _build_accounts(settings, rng, fake)
    opp_account_idx = sorted(rng.choice(len(accounts), settings.opportunities, replace=False))
    for i in opp_account_idx:
        accounts[i].has_opportunity = True

    opportunities = _build_opportunities(
        settings, rng, [accounts[i] for i in opp_account_idx], history_start
    )
    opp_by_account = {o.account_id: o for o in opportunities}
    contacts, contacts_by_account, internal = _build_contacts(
        settings, rng, fake, accounts, opp_by_account
    )
    campaigns, by_channel = _build_campaigns(settings, rng)

    for opp in opportunities:
        exposed = [c for c in CHANNELS if rng.random() < settings.channel_exposure[c]]
        if not exposed:
            exposed = [_weighted_choice(rng, settings.channel_exposure)]
        opp.exposure = exposed

    return World(
        accounts=accounts,
        contacts=contacts,
        campaigns=campaigns,
        opportunities=opportunities,
        campaigns_by_channel=by_channel,
        contacts_by_account=contacts_by_account,
        internal_contacts=internal,
        history_start=history_start,
        as_of=as_of,
    )


def _build_accounts(
    settings: GeneratorSettings, rng: np.random.Generator, fake: Faker
) -> list[Account]:
    accounts: list[Account] = []
    used_domains: set[str] = {settings.internal_domain}
    for i in range(settings.accounts):
        name = fake.company()
        slug = _slug(name)
        domain = f"{slug}.{TLDS[int(rng.integers(len(TLDS)))]}"
        n = 2
        while domain in used_domains:
            domain = f"{slug}{n}.{TLDS[int(rng.integers(len(TLDS)))]}"
            n += 1
        used_domains.add(domain)
        with_scheme = rng.random() < settings.website_with_scheme_share
        accounts.append(
            Account(
                account_id=f"syn_acc_{i + 1:04d}",
                name=name,
                domain=domain,
                website=f"https://www.{domain}" if with_scheme else domain,
                industry=settings.industries[int(rng.integers(len(settings.industries)))],
                employee_band=_weighted_choice(
                    rng, {b: settings.employee_band_weights[b] for b in EMPLOYEE_BANDS}
                ),
            )
        )
    return accounts


def _build_opportunities(
    settings: GeneratorSettings,
    rng: np.random.Generator,
    opp_accounts: list[Account],
    history_start: int,
) -> list[Opportunity]:
    as_of = int(settings.as_of.timestamp())
    no_roles = settings.dq["opps_without_contact_roles"]
    alt_share = settings.dq["no_role_alt_email_domain_share"]
    opportunities: list[Opportunity] = []
    for i, account in enumerate(opp_accounts):
        cycle = int(rng.integers(settings.cycle_days[0], settings.cycle_days[1] + 1)) * DAY
        latest_created = as_of - cycle - DAY
        created = int(rng.integers(history_start, latest_created + 1))
        amount = float(rng.lognormal(math.log(settings.amount_median_usd), settings.amount_sigma))
        amount = max(500.0, min(settings.amount_cap_usd, round(amount, -2)))
        has_roles = bool(rng.random() >= no_roles)
        opportunities.append(
            Opportunity(
                opp_id=f"syn_opp_{i + 1:04d}",
                account_id=account.account_id,
                opp_type=_weighted_choice(
                    rng, {t: settings.opp_type_weights[t] for t in OPP_TYPES}
                ),
                amount_usd=amount,
                created_at=created,
                closed_at=created + cycle,
                has_roles=has_roles,
                alt_email_domain=(not has_roles) and bool(rng.random() < alt_share),
            )
        )
    return opportunities


def _build_contacts(
    settings: GeneratorSettings,
    rng: np.random.Generator,
    fake: Faker,
    accounts: list[Account],
    opp_by_account: dict[str, Opportunity],
) -> tuple[list[Contact], dict[str, list[Contact]], list[Contact]]:
    used_emails: set[str] = set()
    account_domains = {a.domain for a in accounts}
    contacts: list[Contact] = []
    by_account: dict[str, list[Contact]] = {}
    missing_share = settings.dq["contacts_missing_account"]
    counter = 0

    for account in accounts:
        opp = opp_by_account.get(account.account_id)
        low, high = (
            settings.contacts_per_opp_account if opp else settings.contacts_per_other_account
        )
        n = int(rng.integers(low, high + 1))
        domain = account.domain
        if opp is not None and opp.alt_email_domain:
            domain = f"{account.domain.split('.')[0]}-mail.net"
            while domain in account_domains:
                domain = f"x{domain}"
        members: list[Contact] = []
        for j in range(n):
            counter += 1
            local = f"{_ascii_name(fake.first_name())}.{_ascii_name(fake.last_name())}"
            if j < len(settings.roles):
                role = settings.roles[j]
            else:
                role = settings.roles[int(rng.integers(len(settings.roles)))]
            on_alt = domain != account.domain
            missing = (not on_alt) and bool(rng.random() < missing_share)
            contact = Contact(
                contact_id=f"syn_con_{counter:05d}",
                account_id=account.account_id,
                email=_unique_email(local, domain, used_emails),
                role=role,
                record_account_id=None if missing else account.account_id,
            )
            members.append(contact)
        contacts.extend(members)
        by_account[account.account_id] = members
        if opp is not None:
            opp.committee = [c.contact_id for c in members]

    internal: list[Contact] = []
    n_internal = max(3, round(len(opp_by_account) * 0.05))
    opp_account_ids = sorted(opp_by_account)
    for _ in range(n_internal):
        counter += 1
        account_id = opp_account_ids[int(rng.integers(len(opp_account_ids)))]
        local = f"{_ascii_name(fake.first_name())}.{_ascii_name(fake.last_name())}"
        contact = Contact(
            contact_id=f"syn_con_{counter:05d}",
            account_id=account_id,
            email=_unique_email(local, settings.internal_domain, used_emails),
            role=None,
            is_internal=True,
            record_account_id=account_id,
        )
        internal.append(contact)
    contacts.extend(internal)
    return contacts, by_account, internal


def _build_campaigns(
    settings: GeneratorSettings, rng: np.random.Generator
) -> tuple[list[Campaign], dict[str, list[Campaign]]]:
    campaigns: list[Campaign] = []
    by_channel: dict[str, list[Campaign]] = {c: [] for c in CAMPAIGN_CHANNELS}
    counter = 0
    for channel in CAMPAIGN_CHANNELS:
        types = settings.campaign_source_types[channel]
        low, high = settings.campaign_cost_usd[channel]
        for _ in range(settings.campaigns_per_channel[channel]):
            counter += 1
            campaign = Campaign(
                campaign_id=f"syn_cmp_{counter:03d}",
                channel=channel,
                source_type=types[int(rng.integers(len(types)))],
                topic=TOPICS[int(rng.integers(len(TOPICS)))],
                cost_usd=round(float(rng.uniform(low, high)), -1) if high > 0 else 0.0,
            )
            campaigns.append(campaign)
            by_channel[channel].append(campaign)

    n_unmapped = round(settings.dq["unmapped_campaign_types"] * len(campaigns))
    if n_unmapped:
        for i in sorted(rng.choice(len(campaigns), n_unmapped, replace=False)):
            campaign = campaigns[int(i)]
            campaign.is_unmapped = True
            options = settings.unmapped_campaign_types
            campaign.source_type = options[int(rng.integers(len(options)))]
    return campaigns, by_channel


def campaign_name(campaign: Campaign, start_date: int) -> str:
    day = datetime.fromtimestamp(start_date, UTC)
    quarter = (day.month - 1) // 3 + 1
    return f"{day.year}-Q{quarter} {CHANNEL_LABELS[campaign.channel]}: {campaign.topic}"
