# Multi-touch revenue attribution: implementation plan

Dec 27, 2026 · Ajinkya Gavhane

## Overview

Build `multi-touch`: an open-source dbt project that joins marketing and sales touches to closed-won opportunities in Salesforce (v1) and HubSpot (v1.1). It splits each deal’s revenue across channels and campaigns under eight attribution models (six rule-based, two data-driven), and shows how much the credit moves between models. Everything runs on free tiers.

**Goals**

- One canonical data contract that every source maps into, so the attribution models never depend on which CRM a company runs.
- Explicit, configurable touchpoint rules (section “Touchpoint rules”), versioned in YAML, with every rule visible in the output.
- A synthetic data generator that writes the same contract and can also seed real CRM sandboxes through their APIs.
- A dashboard that compares models side by side and shows data-quality health (match rates, fallback share, unattributed revenue).
- Optional write-back of attribution results to CRM fields, behind a human approval gate.

**Non-goals for v1**

- Proving that a channel caused revenue. Attribution splits credit; incrementality needs holdout tests. The dashboard states this plainly.
- Real-time streaming. Batch runs (daily) are enough.
- Ad-spend ROI from ad platform APIs. Spend comes from an optional CSV seed instead.
- Lead and account scoring.

**Success criteria**

- `make demo` runs generate → load → `dbt build` → dashboard from a fresh clone in under 10 minutes on a laptop.
- For every model, the sum of credit per opportunity equals its `amount_usd` to within 0.01, enforced by a dbt test.
- A hand-computed golden fixture of 5 opportunities matches the model output exactly.
- The same dbt models run unchanged on synthetic, Salesforce and HubSpot data; only staging models differ.

## Architecture

Data flows one way through five layers: sources → extract → raw tables → dbt (staging → canonical → touch rules → models) → outputs. Only the staging layer knows which CRM the data came from.

```
Salesforce (Dev Edition) ─┐ dlt extract
HubSpot (test acct, v1.1) ─┤ dlt extract
Synthetic generator ───────┤ CSV load
dbt seeds (channel map) ───┘ dbt seed
            │
            ▼
DuckDB warehouse: raw_salesforce · raw_hubspot · raw_synthetic
            │
            ▼
dbt Core project:
  Staging (per-source adapters) → Canonical (6-table contract) → Touch rules (R1–R6, from YAML) → Attribution (6 rule-based models)
            │  reads marts
            ├──► Python models (Markov + Shapley)
            ├──► Dashboard (Evidence: model comparison, DQ)
            └──► Write-back plan (diff CSV, no writes) → Human approval → apply --confirm ──► writes custom fields back to Salesforce
```

Everything below the canonical contract is source-agnostic. The only path back into a CRM runs through the approval step.

| Layer | Tool | Free tier | Why this choice |
| --- | --- | --- | --- |
| CRM sandboxes | Salesforce Developer Edition, HubSpot developer test account | Free | Real objects, real API pagination and limits |
| Extract | dlt (Python) with its Salesforce and HubSpot sources | Open source | Incremental loads, schema inference, writes straight to DuckDB |
| Synthetic data | Python generator (Faker + NumPy) | Open source | Writes the canonical contract, or seeds the CRMs via API |
| Warehouse | DuckDB (local file); BigQuery sandbox as an optional target | Free | Zero setup; dbt-duckdb adapter |
| Transform | dbt Core + dbt-duckdb | Open source | Tests, docs, lineage graph for the README |
| Data-driven models | Python (dbt Python model or a standalone script reading DuckDB) | Open source | Markov and Shapley are awkward in SQL |
| Dashboard | Evidence.dev (SQL + Markdown) | Open source; static build on GitHub Pages | Reads DuckDB directly, deploys as a static site |
| Write-back | Python CLI using simple-salesforce / HubSpot API client | Open source | Batch upserts behind an approval step |
| CI | GitHub Actions | Free for public repos | Runs `make demo` and `dbt build` on every PR |

Check each CRM’s current API call limits before the extract and seeding phases; do not hard-code numbers from memory.

## Repository structure

One repo, one dbt project, one Python package. Claude Code creates this tree in phase 0.

```
multi-touch/
├── Makefile                      # demo, generate, load, build, test, dashboard, writeback-plan, writeback-apply
├── pyproject.toml                # package: mta (Python 3.11–3.13)
├── .env.example                  # SF_USERNAME, SF_PASSWORD, SF_SECURITY_TOKEN, SF_DOMAIN, HUBSPOT_ACCESS_TOKEN
├── config/
│   ├── attribution_rules.yml     # every touchpoint rule and model parameter
│   └── generator.yml             # synthetic data volumes and distributions
├── mta/                          # Python package
│   ├── generator/                # synthetic data -> canonical CSVs or CRM seeding
│   ├── extract/                  # dlt pipelines: salesforce.py, hubspot.py
│   ├── seed_crm/                 # push synthetic data into SF / HubSpot sandboxes
│   ├── datadriven/               # markov.py, shapley.py
│   └── writeback/                # plan.py (diff), apply.py (idempotent upsert)
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml              # duckdb target, optional bigquery target
│   ├── seeds/
│   │   ├── channel_map.csv       # source campaign type / utm_medium -> channel
│   │   ├── internal_domains.csv
│   │   └── campaign_costs.csv    # optional spend for ROI views
│   ├── models/
│   │   ├── staging/
│   │   │   ├── synthetic/
│   │   │   ├── salesforce/
│   │   │   └── hubspot/
│   │   ├── canonical/            # canon_* views: union of the active source's staging models
│   │   ├── intermediate/         # int_touches_clean, int_touch_to_opp, int_milestones
│   │   └── marts/                # fct_attribution, agg_channel_credit, dq_attribution_health
│   ├── macros/                   # credit_first_touch(), credit_w_shaped(), ...
│   └── tests/                    # singular tests: credit reconciliation, golden fixture
├── fixtures/golden/              # 5 hand-built opportunities + expected credit per model
├── dashboard/                    # Evidence.dev project
├── tests/                        # pytest for generator, data-driven models, writeback
└── docs/                         # case study, architecture image, rule rationale
```

The active source is a dbt var: `dbt build --vars '{source_system: salesforce}'`. Canonical models select from the matching staging folder.

## Canonical data contract

Seven tables form the contract (six in the original draft; `canon_leads` was added in phase 1). Every source’s staging models must output exactly these columns and types; dbt schema tests enforce it. All timestamps are UTC and all money is USD.

```sql
CREATE TABLE canon_accounts (
    account_id        VARCHAR PRIMARY KEY,   -- prefixed: 'sf_', 'hs_', 'syn_'
    domain            VARCHAR,               -- lower-cased, no 'www.'
    name              VARCHAR,
    industry          VARCHAR,
    employee_band     VARCHAR,               -- '1-50' | '51-200' | '201-1000' | '1001-5000' | '5000+'
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_contacts (
    contact_id        VARCHAR PRIMARY KEY,
    account_id        VARCHAR,               -- NULL allowed; resolved by domain in int_contacts_resolved
    email             VARCHAR,               -- lower-cased
    created_at        TIMESTAMP,
    became_lead_at    TIMESTAMP,             -- MQL / lead-created milestone; NULL if unknown
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_campaigns (
    campaign_id       VARCHAR PRIMARY KEY,
    name              VARCHAR NOT NULL,
    source_type       VARCHAR,               -- raw type from the source, mapped via seeds/channel_map.csv
    channel           VARCHAR NOT NULL,      -- canonical channel, see Touchpoint rules
    start_date        DATE,
    cost_usd          DOUBLE,                -- optional, from seeds/campaign_costs.csv
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_leads (                   -- added in phase 1; empty for CRMs without leads
    lead_id           VARCHAR PRIMARY KEY,
    email             VARCHAR,               -- lower-cased
    converted_contact_id VARCHAR,            -- set when the lead was converted
    created_at        TIMESTAMP,
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_touches (
    touch_id          VARCHAR PRIMARY KEY,
    contact_id        VARCHAR,               -- exactly one of contact_id / lead_id is set
    lead_id           VARCHAR,               -- re-keyed to a contact in int_touches_flagged (R2)
    campaign_id       VARCHAR,               -- NULL for touches without a campaign (organic form fill)
    channel           VARCHAR NOT NULL,
    touch_event       VARCHAR NOT NULL,      -- 'attended' | 'replied' | 'clicked' | 'form_submit' | 'meeting_held' | ...
    touch_at          TIMESTAMP NOT NULL,
    sent_at           TIMESTAMP,             -- send time of the email a click/reply answers (scanner rule)
    utm_source        VARCHAR,
    utm_medium        VARCHAR,
    utm_campaign      VARCHAR,
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_opportunities (
    opp_id            VARCHAR PRIMARY KEY,
    account_id        VARCHAR NOT NULL,
    opp_type          VARCHAR,               -- 'new_business' | 'expansion' | 'renewal'
    amount_usd        DOUBLE NOT NULL,
    created_at        TIMESTAMP NOT NULL,
    closed_at         TIMESTAMP,
    is_closed         BOOLEAN NOT NULL,
    is_won            BOOLEAN NOT NULL,
    source_system     VARCHAR NOT NULL
);

CREATE TABLE canon_opp_contacts (
    opp_id            VARCHAR NOT NULL,
    contact_id        VARCHAR NOT NULL,
    match_method      VARCHAR NOT NULL,      -- always 'contact_role' here; int_opp_contacts adds 'association' | 'account_fallback'
    is_primary        BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (opp_id, contact_id)
);
```

Contract notes (phase 1):

- Seven tables, not six: `canon_leads` was added, and `canon_touches` gained `lead_id` and `sent_at`, so lead resolution (R2) and the scanner rule (R1) run once, source-agnostically, in the intermediate layer.
- Contracts are enforced with dbt model contracts (`contract: {enforced: true}`): a staging model with a missing, extra or mistyped column fails the build.
- Staging models derive `channel` from `seeds/channel_map.csv` with the shared macros `channel_map()` and `touch_channel()`; generator CSVs carry no channel column.
- `canon_opp_contacts` holds only the links the source states. R2 precedence is applied in `int_opp_contacts`.
- Rules reach dbt as one var: `mta dbt-vars` validates `config/attribution_rules.yml` and emits `{source_system, rules_version, rules}`; SQL reads values with the `rule('a.b')` macro.

**Output tables (marts)**

| Table | Grain | Key columns |
| --- | --- | --- |
| `fct_attribution` | one row per opp × touch × model | opp\_id, touch\_id, model, credit\_share, credit\_usd, rules\_version |
| `agg_channel_credit` | channel × model × close month | channel, model, month, credit\_usd, deals\_touched, cost\_usd, roi. Credit is booked to the deal's close month and campaign cost to the campaign's start month, so compare ROI on totals across months; roi is NULL without cost. |
| `agg_campaign_credit` | campaign × model | campaign\_id, model, credit\_usd (won deals), pipeline\_usd (the same shares applied to every closed in-scope deal, won and lost, at `amount_usd` until stage history is available), cost\_usd, roi |
| `dq_attribution_health` | one row per run | won\_opps, won\_usd, pct\_opps\_zero\_touch, pct\_won\_opps\_account\_fallback, pct\_won\_opps\_association, pct\_touches\_unmapped\_channel, pct\_leads\_unconverted, pct\_touches\_duplicate, pct\_touches\_internal, pct\_touches\_excluded\_event, pct\_touches\_scanner\_click, pct\_credit\_account\_fallback, pct\_credit\_unattributed (credit metrics from the linear model). All pct\_\* are 0–1 fractions. |

`rules_version` is the first 12 hex characters of a SHA-256 over the parsed, key-sorted `config/attribution_rules.yml` (so formatting and key order do not change it; `mta rules-hash` prints it), so any result can be traced to the exact rules that produced it.

## Touchpoint rules

A touch counts only if it is an engaged action by a known person, inside the deal’s window, after deduplication. These are opinionated defaults for B2B enterprise deals. Every rule lives in `config/attribution_rules.yml`, so a company can change it without touching SQL.

### R1. What counts as a touch

A touch is a timestamped interaction tied to a `contact_id` where the person did something. Passive exposure (an ad impression, an email delivered or opened) never counts, because it cannot be tied to a person reliably. Email opens are excluded because privacy features in mail apps pre-load images and inflate opens.

| Channel | Counts as a touch | Does not count | Typical source |
| --- | --- | --- | --- |
| `paid_ad` | Identified form submit or session with `utm_medium` in cpc, paid\_social, display | Impressions; anonymous clicks | Form UTMs, SF Campaign type Advertisement |
| `webinar` | Attended (live or on-demand) | Registered but did not attend (kept as `touch_event = registered`, excluded by default) | Campaign member status, HubSpot marketing events |
| `cold_email` | Reply; link click more than 120 s after send | Delivered, opened, clicks within 120 s of send (security scanners) | Sequencer activity logs |
| `event` | Booth scan, meeting at the event | Registration only | Campaign member status |
| `content` | Gated download (form submit) | Ungated page views | Form submissions |
| `organic` | Form submit with no paid UTM (search, direct) | Anonymous visits | Forms, HubSpot analytics source |
| `referral_partner` | Partner-registered deal or partner intro | — | Opportunity source fields |
| `sales_outreach` | Meeting held from SDR/AE outreach | Calls not connected | Tasks / meetings |

Raw campaign types and UTM mediums map to these channels through `seeds/channel_map.csv`. A touch whose type is not in the map lands in channel `unmapped` and raises the `pct_touches_unmapped_channel` health metric.

### R2. Identity: which people belong to a deal

Contacts link to an opportunity in this order of precedence; the first that yields at least one contact wins.

1. `contact_role`: Salesforce OpportunityContactRole, or HubSpot deal–contact associations.
2. `association`: any contact whose email domain matches the opportunity account’s domain and who has a touch in the window.
3. `account_fallback`: all contacts on the account. Because precedence means every touch on such an opportunity is a fallback touch, the model shares are computed as usual and then scaled by `account_fallback_weight` (default 1.0, configurable to 0.5); the remaining `1 − account_fallback_weight` of the amount goes to one synthetic touch in channel `unattributed`. Credit still sums to `amount_usd`, and the uncertainty stays visible.

Salesforce leads: touches on a converted lead move to `Lead.ConvertedContactId`. Unconverted leads are matched to an existing contact by email; if no match, they are dropped and counted in `pct_leads_unconverted`.

### R3. The attribution window

A touch qualifies for an opportunity if `opp.created_at − lookback_days ≤ touch_at ≤ opp.closed_at`. Default `lookback_days = 180`, matching enterprise cycles. Touches before opp creation are tagged `phase = pre_opp` (sourcing); touches after are `post_opp` (acceleration). Dashboards can show either or both. Touches after close never count.

### R4. Deduplication

1. Same contact, same channel, same campaign within 24 hours → one touch (the earliest). Touches with `campaign_id` NULL are grouped by (contact, channel) instead. Implementation: consecutive touches in a group less than `same_campaign_hours` apart form one cluster, and only the cluster's earliest touch is kept.
2. Each (contact, campaign) pair counts at most once per opportunity window, so a 6-email nurture is one touch, not six; the earliest qualifying touches are kept. For touches with `campaign_id` NULL the pair is (contact, channel). Configurable via `max_touches_per_contact_campaign`.
3. Ties on `touch_at` break by `touch_id` ascending, so every run is deterministic.

### R5. Milestones (for U- and W-shaped)

- **First touch (FT):** the earliest qualifying touch.
- **Lead creation touch (LC):** the last qualifying touch on or before the earliest `became_lead_at` of the deal’s contacts. If that date is unknown, LC is skipped.
- **Opportunity creation touch (OC):** the last qualifying touch on or before `opp.created_at`. If every qualifying touch is after `opp.created_at`, OC falls back to the last qualifying touch before close, and `fct_attribution.oc_fallback = true` records it.

When two milestones fall on the same touch, that touch gets both weights.

### R6. Scope and exclusions

- v1 attributes `opp_type = new_business` only; expansion and renewal are a config switch.
- Contacts at domains in `seeds/internal_domains.csv` (employees, test accounts) are removed.
- **Zero-touch deals:** a won deal with no qualifying touch gets one synthetic touch in channel `unattributed`, so credit always sums to won revenue and the gap stays visible. In `fct_attribution` that row has `touch_id = 'unattributed'` and `unattributed_reason = 'zero_touch'`; the account-fallback remainder (R2) uses the same row with `unattributed_reason = 'account_fallback_remainder'`.
- **Revenue basis:** closed-won `amount_usd`. A pipeline view uses the amount at creation from stage history when available.

### Default config

```yaml
# config/attribution_rules.yml
version: 1
scope:
  opp_types: [new_business]
  include_lost: false            # true -> also attribute pipeline on lost deals
window:
  lookback_days: 180
  include_post_opp_touches: true
identity:
  precedence: [contact_role, association, account_fallback]
  account_fallback_weight: 1.0
touch_events:
  include: [attended, replied, clicked, form_submit, booth_scan, meeting_held, partner_registered]
  exclude: [impression, delivered, opened, registered]
  scanner_click_seconds: 120
dedupe:
  same_campaign_hours: 24
  max_touches_per_contact_campaign: 1
models:
  time_decay_half_life_days: 30
  u_shaped: { first: 0.40, opp_creation: 0.40, middle: 0.20 }
  w_shaped: { first: 0.30, lead_creation: 0.30, opp_creation: 0.30, middle: 0.10 }
  markov_order: 1
  shapley_max_channels: 12
zero_touch_channel: unattributed
```

## Attribution models

Eight models ship: six rule-based in SQL (v1) and two data-driven in Python (v2). The rule-based six are first touch, last touch (pre-opp), linear, time decay, U-shaped and W-shaped. For one opportunity with amount A and ordered qualifying touches 1…n, each model assigns a share sᵢ with Σ sᵢ = 1, and creditᵢ = sᵢ × A.

| Model | Share rule | n = 1 | n = 2 | Answers |
| --- | --- | --- | --- | --- |
| First touch | s₁ = 1 | 1 | 1, 0 | What starts conversations? |
| Last touch (pre-opp) | s at OC = 1 | 1 | OC gets 1 | What converts to pipeline? |
| Linear | sᵢ = 1/n | 1 | 0.5, 0.5 | Who was involved at all? |
| Time decay | weight 2^(−Δdᵢ / h), normalised | 1 | weighted | What happened near the decision? |
| U-shaped | FT 0.40, OC 0.40, rest share 0.20 | 1 | 0.5, 0.5 | Sourcing plus conversion |
| W-shaped | FT 0.30, LC 0.30, OC 0.30, rest share 0.10 | 1 | split by milestones | Full-funnel enterprise view |
| Markov (v2) | removal effect per channel | — | — | Which channel’s absence loses the most deals? |
| Shapley (v2) | average marginal contribution | — | — | Fair split across channel combinations |

**Time decay.** Δdᵢ is the days from touch i to `opp.closed_at`, h is `time_decay_half_life_days` (default 30: with a 7-day half-life a touch 30 days before close would get 5% of the weight of a touch at close, which turns time decay into last touch for 180-day cycles).

```latex
s_i = \frac{2^{-\Delta d_i / h}}{\sum_{j=1}^{n} 2^{-\Delta d_j / h}}
```

**U- and W-shaped edge cases.** If there are no middle touches, the middle weight is redistributed pro rata to the milestones. If milestones coincide, that touch gets the summed weight. If LC is unknown (W-shaped), its 0.30 is split equally between FT and OC. For account-fallback opportunities, shares are then scaled by `account_fallback_weight` and the remainder goes to `unattributed` (R2).

**Markov removal effect (v2).** Build a first-order transition matrix over channel states with `start`, `conversion` and `null` states, using paths from both won and lost opportunities (lost paths end in `null`). P(conv) is the probability of reaching `conversion` from `start`. Removing channel c redirects its transitions to `null`.

```latex
RE_c = 1 - \frac{P(\text{conv} \mid c \text{ removed})}{P(\text{conv})}, \qquad \text{credit}_c = \frac{RE_c}{\sum_k RE_k} \times \text{total won revenue}
```

**Shapley (v2).** v(S) is the conversion rate of paths whose channel set is a subset of S, computed from won and lost opportunities. N is the channel set, capped at `shapley_max_channels` to keep 2^N tractable.

```latex
\phi_c = \sum_{S \subseteq N \setminus \{c\}} \frac{|S|!\,(|N|-|S|-1)!}{|N|!}\,\bigl(v(S \cup \{c\}) - v(S)\bigr)
```

Data-driven models need lost opportunities, so `canon_opportunities` must include closed-lost deals even though rule-based models only credit won ones. Markov and Shapley produce channel-level credit, not per-touch rows; they write to `agg_channel_credit` only.

## Source adapters

Each adapter is a folder of dbt staging models that turn one source’s raw tables into the canonical contract. Salesforce ships in v1 because its Campaign and CampaignMember objects already model marketing touches; HubSpot follows in v1.1.

### Salesforce (v1): standard objects

| Canonical table | Salesforce source | Key fields |
| --- | --- | --- |
| `canon_accounts` | Account | Id, Name, Website (→ domain), Industry, NumberOfEmployees |
| `canon_contacts` | Contact (+ converted Lead) | Id, AccountId, Email, CreatedDate; MQL date from a custom field if present |
| `canon_campaigns` | Campaign | Id, Name, Type, StartDate, ActualCost |
| `canon_touches` | CampaignMember (+ Task/Event for `sales_outreach`) | ContactId, LeadId, CampaignId, Status, HasResponded, FirstRespondedDate, CreatedDate |
| `canon_opportunities` | Opportunity | Id, AccountId, Type, Amount, CreatedDate, CloseDate, IsClosed, IsWon, CurrencyIsoCode |
| `canon_opp_contacts` | OpportunityContactRole, else account fallback | OpportunityId, ContactId, IsPrimary |

Salesforce rules:

- A touch’s event comes from `CampaignMember.Status` mapped through `channel_map.csv` (for example Webinar + Attended → `webinar/attended`; Webinar + Registered → `webinar/registered`, excluded by default).
- `touch_at` = `FirstRespondedDate` when present, else `CreatedDate`. FirstRespondedDate is a date, not a timestamp; cast it to midnight UTC and note the loss of precision.
- Leads: `LeadId` rows are re-keyed to `Lead.ConvertedContactId` when `IsConverted = true`.
- Multi-currency orgs: convert `Amount` with the CurrencyType / DatedConversionRate objects if they exist; otherwise assume USD and log a warning.
- Use `OpportunityHistory` (or `OpportunityFieldHistory` on Amount) for the pipeline-at-creation view.

### HubSpot (v1.1)

| Canonical table | HubSpot source | Key properties |
| --- | --- | --- |
| `canon_accounts` | Companies | hs\_object\_id, domain, name, industry, numberofemployees |
| `canon_contacts` | Contacts | hs\_object\_id, email, createdate, associated company, hs\_lifecyclestage\_marketingqualifiedlead\_date |
| `canon_campaigns` | Marketing events, forms and sequences treated as campaigns | event / form / sequence id and name |
| `canon_touches` | Form submissions (with UTM fields), marketing event attendance, sequence email replies and clicks, meetings | per-engagement timestamp and type |
| `canon_opportunities` | Deals | hs\_object\_id, amount, createdate, closedate, dealstage, hs\_is\_closed\_won, pipeline |
| `canon_opp_contacts` | Deal–contact associations | deal id, contact id |

HubSpot rules:

- Never use `hs_analytics_source` as a multi-touch signal; it holds one original source per contact. Use it only as a fallback `organic` vs `paid` hint for the first form fill.
- Closed-won detection depends on the pipeline’s stage definitions; read pipeline stages and mark deals won by stage metadata, not by stage label text.
- The raw table and column names depend on how dlt flattens HubSpot objects and associations. Write the HubSpot staging models only after one real extract, and record the observed names in `docs/hubspot_raw_schema.md`.
- Verify every property name above against the live account before use; custom portals can differ.

### Synthetic

The generator writes canonical-shaped CSVs, so `staging/synthetic/` models are thin pass-throughs that only cast types. This keeps the demo path identical to the CRM path from the canonical layer onwards.

## Synthetic data generator

The generator produces a seeded, reproducible B2B dataset with a known ground truth: each channel gets a planted effect on win probability, so the data-driven models can be checked against the answer. All volumes and distributions below are design defaults in `config/generator.yml`, not industry benchmarks.

**Entities and default volumes**

| Entity | Default | How it’s generated |
| --- | --- | --- |
| Accounts | 400 | Faker company names, unique domains, industry and employee band from weighted lists |
| Contacts | 5 to 8 per opportunity account (buying committee), 1 to 3 on others | Emails on the account domain; roles: champion, economic buyer, technical, procurement |
| Campaigns | 40 across all channels in R1 | Names like `2026-Q2 Webinar: Procurement AI`; costs from per-channel ranges |
| Opportunities | 250, about 25% won | Amounts log-normal, median 40k USD, capped at 500k; cycle length 60 to 270 days |
| Touches | about 15k before dedupe | Per-contact Poisson process over 12 months; includes noise events (opens, scanner clicks, registrations) that the rules must drop |

**Planted ground truth**

- Each channel has a `lift` parameter (for example webinar 1.6, paid\_ad 1.1, cold\_email 1.3) that multiplies an opportunity’s odds of winning when its buying committee is exposed to that channel in the window: logit(p) = intercept + Σ ln(lift_c) · exposed_c, with the intercept solved so the mean win probability equals `base_win_rate`. Each deal is exposed to a random subset of channels (`channel_exposure`), so exposure varies between deals. (Multiplying the probability directly pushes most multi-channel deals past 1.)
- Win/loss is drawn after touches are generated, so causality runs touches → outcome.
- The generator writes `ground_truth.json` with the lifts. A pytest asserts that the Markov channel ranking matches the planted lift ranking for the top 3 channels. That test runs on a separate fixed-seed dataset of 3,000 opportunities (`ground_truth_check.opportunities` in `generator.yml`), because ~60 won deals in the demo dataset cannot separate lifts of 1.6, 1.3 and 1.1 reliably.

**Built-in data-quality problems** (each toggleable, so the health dashboard has something to show)

- 30% of opportunities with no contact roles (forces `account_fallback`).
- 10% of touches on unconverted leads; half of them convertible by email match.
- 5% of won deals with zero qualifying touches (tests `unattributed`).
- 3% duplicate touches within 24 hours; 2% touches from internal domains.
- 5% campaign types missing from `channel_map.csv` (tests `unmapped`).

**Two output modes**

1. `mta generate --out data/synthetic/` writes canonical CSVs for the local demo.
2. `mta seed-crm --target salesforce|hubspot` pushes the same dataset into a Developer Edition org or HubSpot test account through their APIs. It creates Accounts, Contacts, Leads, Campaigns, CampaignMembers, Opportunities and OpportunityContactRoles in dependency order, stores a local `id_map.json` (synthetic id → CRM id) so re-runs update instead of duplicating, and batches writes to stay within API limits. Historical `CreatedDate` values cannot be set through the API unless the org enables the “Set Audit Fields upon Record Creation” permission (verify in the Developer Edition org), so by default store the synthetic timestamps in custom date-time fields (for example `MTA_Created_At__c`) and have the Salesforce staging models prefer those fields when present.

## Extraction, write-back and approval

Extraction is incremental and read-only; write-back is opt-in, two-step, and never runs without a human approving a diff.

### Extraction

- `mta extract --source salesforce|hubspot` runs a dlt pipeline into `data/warehouse.duckdb`, schema `raw_salesforce` or `raw_hubspot`.
- Incremental cursor: `SystemModstamp` for Salesforce objects, the last-modified property for HubSpot objects. The first run is a full load.
- Objects pulled (Salesforce): Account, Contact, Lead, Campaign, CampaignMember, Opportunity, OpportunityContactRole, OpportunityHistory, Task, Event, plus CurrencyType if present. HubSpot: companies, contacts, deals, deal pipelines, associations, form submissions, marketing events, engagements.
- Retries with exponential backoff on 429 and 5xx responses; stop and report when the remaining daily API allowance falls below a configurable floor.
- Credentials come only from `.env`; they are never logged or written to the warehouse.

### Write-back (Salesforce first)

Results go to custom fields on Opportunity and Campaign, so sales and marketing see them in the CRM:

| Object | Field | Value |
| --- | --- | --- |
| Opportunity | `MTA_First_Touch_Channel__c` | channel of the FT touch |
| Opportunity | `MTA_Sourcing_Channel__c` | channel with the highest W-shaped credit |
| Opportunity | `MTA_Touch_Count__c` | qualifying touches |
| Campaign | `MTA_W_Shaped_Revenue__c` | W-shaped credit USD |
| Campaign | `MTA_Linear_Revenue__c` | linear credit USD |
| Both | `MTA_Rules_Version__c` | rules hash from the run |

**Two-step flow with approval gate**

1. `mta writeback plan` compares the latest marts with the CRM’s current field values and writes `writeback_plan.csv` (record id, field, old value, new value) plus a summary: records changed, total USD moved per channel.
2. A human reviews the plan. `mta writeback apply --plan writeback_plan.csv --confirm` writes only the rows in that file.
3. Writes are idempotent: upsert by record id, skip rows whose value already matches, and record each applied plan in a local `writeback_log` table with its rules hash.
4. A run refuses to apply if the plan is older than 24 hours or the rules hash changed since it was made.
5. Field creation in the sandbox is a documented manual step (Setup → Object Manager); the CLI checks the fields exist and stops with a clear message if they don’t.

## Testing and data quality

Three test layers guard correctness: dbt tests on the data, a golden fixture on the logic, and pytest on the Python. CI fails on any of them.

**dbt tests**

| Test | Applies to | Fails when |
| --- | --- | --- |
| `unique`, `not_null` | every primary key in the contract | duplicates or missing keys |
| `accepted_values` | `channel`, `touch_event`, `match_method`, `model` | a value outside the taxonomy |
| `relationships` | touches → contacts, opp\_contacts → opportunities | orphan rows |
| `credit_reconciles` (singular) | `fct_attribution` | \|Σ credit\_usd per opp and model − amount\_usd\| > 0.01 |
| `shares_in_range` (singular) | `fct_attribution` | any share < 0 or > 1 |
| `window_respected` (singular) | `int_touch_to_opp` | a touch outside R3’s window |
| `no_internal_touches` (singular) | `int_touches_clean` | a contact on an internal domain |
| `dq_thresholds` (warn) | `dq_attribution_health` | fallback share > 40%, unmapped touches > 5%, zero-touch won deals > 10% (levels in `dbt/macros/dq.sql`, also published in `marts.rules_applied`) |

**Golden fixture** (`fixtures/golden/`)

Six hand-built opportunities with the expected share for every rule-based model, computed by hand in `fixtures/golden/expected.csv` (worked arithmetic in `fixtures/golden/README.md`; run with `make golden`):

1. One touch only (every model gives it 1.0).
2. Two touches, FT = OC (milestone collision).
3. Five touches with LC known (standard W-shaped).
4. Touches only through account fallback with weight 0.5 (half the amount lands on `unattributed`).
5. A won deal with zero touches (→ `unattributed`).
6. Every touch after opp creation (OC fallback). Added in phase 2, because the synthetic data never triggers this rule.

A singular dbt test compares model output to `expected.csv` row by row.

**pytest**

- Generator: same seed → byte-identical output; volumes match `generator.yml` within 5%; every planted data-quality problem appears.
- Data-driven models: Markov top-3 channel ranking matches the planted lifts; Shapley values sum to total won revenue.
- Write-back: `plan` on unchanged data produces an empty diff; `apply` twice on the same plan writes nothing the second time; an expired plan is refused.

## Build phases

Eight phases run in order, and each one ends at a gate that must pass before the next begins. Phases 0 to 3 need no CRM account, so the public demo ships before any API work.

| Phase | Scope | Gate to pass before the next phase |
| --- | --- | --- |
| 0 · Scaffold | repo tree, Makefile, CI, dbt-duckdb, config files | `make test` passes in GitHub Actions |
| 1 · Synthetic data + canonical layer | generator, staging/synthetic, canon_*, int_touches_flagged/clean, int_opp_contacts, int_touch_to_opp | contract tests pass; every planted DQ problem shows in dq_attribution_health |
| 2 · Rule-based models | 6 models as macros, fct_attribution, agg tables | credit reconciles to 0.01; golden fixture matches exactly |
| 3 · Dashboard (first public demo) | Evidence: model comparison, campaign view, DQ page | `make demo` under 10 min; site on GitHub Pages |
| 4 · Salesforce adapter | seed-crm, dlt extract, staging/salesforce | won revenue matches the synthetic run; raw schema recorded in docs/ |
| 5 · Write-back | plan / apply CLI, custom fields, writeback_log | re-applying a plan writes 0 rows; expired plans are refused |
| 6 · HubSpot adapter (v1.1) | extract, document raw schema, staging/hubspot | all dbt tests pass on HubSpot data |
| 7 · Markov + Shapley (v2) | mta/datadriven, writes agg_channel_credit | top-3 channels match planted lifts; Shapley sums to won revenue |

Post the case study after phase 3 (synthetic demo) and again after phase 5 (real Salesforce round trip); each gives you its own write-up and Reel.

## Claude Code handoff

Save this doc as `docs/PLAN.md` in an empty repo, then start Claude Code there with the prompt below. It builds one phase per session and stops at each gate.

```markdown
Read docs/PLAN.md fully before writing code. It is the spec for multi-touch.

Rules for this build:
- Work one phase at a time, in order (see "Build phases"). Do not start the next phase until every gate criterion of the current one passes, and show me the passing output.
- At the start of each phase, list the files you will create or change and wait for my OK.
- Write complete, runnable files. No placeholders, no TODO stubs, no "rest unchanged" comments.
- Touchpoint and model logic must follow the "Touchpoint rules" and "Attribution models" sections exactly, and read every parameter from config/attribution_rules.yml. If a rule is ambiguous, ask me; do not invent one.
- Never guess an API field, table or column name. For Salesforce and HubSpot, inspect the real extracted schema first and record it under docs/.
- Never write to a CRM except through `mta writeback apply --confirm` on a plan I approved.
- Secrets only in .env (gitignored). Add .env.example.
- Commit at the end of each phase with a message naming the phase.

Start with Phase 0.
```

## Decision log (Dec 26, 2026)

- Name `multi-touch`, package and CLI `mta`; CRM fields prefixed `MTA_`.
- Python 3.11–3.13; CI on 3.12. Python `duckdb` pinned `>=1.5,<2`: Evidence's DuckDB connector uses the 1.x Node client, which cannot open files written by DuckDB 2.x (tested).
- Accepted rule fixes: account-fallback remainder to `unattributed` (R2), time-decay half-life 30 days, OC fallback to last touch before close (R5), `u_shaped.opp_creation` key, NULL-campaign dedupe by (contact, channel) (R4), 3,000-opp ground-truth dataset for the Markov test.
- Repo made public so CI and GitHub Pages are free.

## Phase 3 notes: dashboard (Dec 28, 2026)

- **Stack:** Evidence 40.1.8 with `@evidence-dev/core-components` 5.4.2 and `@evidence-dev/duckdb` 2.0.1, pinned in `dashboard/package.json` with a lockfile. Evidence's own peer dependencies (svelte 4.2.19, vite 5.4.21, typescript 5.4.2, and others) are pinned as devDependencies: without them npm 10 resolves TypeScript 7 and refuses the install.
- **Data flow:** `dashboard/sources/warehouse/*.sql` run against `data/warehouse.duckdb` (read-only) at build time; Evidence stores the results as parquet and the pages query them in the browser with DuckDB-WASM. Only aggregates leave the warehouse: no person-level rows, emails or names are in any source query.
- **Rules on the site:** the new one-row `marts.rules_applied` holds `rules_version`, `source_system`, the validated rules as JSON and the data-quality warn levels. The methodology and data-quality pages build every parameter they show from it, so a config change can't leave stale numbers on the site (checked: `lookback_days: 90` and half-life 14 render as 90 and 14 with a new hash).
- **Publish guard:** `mta assert-synthetic` refuses the build unless the only `raw_*` schema is `raw_synthetic`, every canonical row has `source_system = 'synthetic'`, and the health mart was built from synthetic data. `make dashboard` runs it first, and the Pages workflow builds through `make demo`, so real CRM data cannot reach the public site.
- **Deploy:** `.github/workflows/pages.yml` runs on push to `main`, builds from freshly generated synthetic data and deploys `dashboard/build` with `actions/deploy-pages`. Base path `/Multi-touch` (`evidence.config.yaml`); the site is `https://ajgavhane.github.io/Multi-touch/`.
- **Network needs:** the source step downloads DuckDB-WASM's parquet extension from `extensions.duckdb.org` at run time. GitHub Actions reaches it directly. Behind an HTTPS proxy, Node must be told to use it (`NODE_USE_ENV_PROXY=1`, Node 22.21+), otherwise the step hangs at "Processing". Evidence's usage telemetry (Segment) is off via `SEND_ANONYMOUS_USAGE_STATS=no`, exported by the Makefile.
- **Gate:** `make demo` from a clean checkout (both installs, generate, load, dbt build, guard, dashboard) took 68 s here.
- **Campaign names** can repeat (same channel, topic and quarter), so the campaign table shows the ID too. Campaign start dates are each campaign's first touch, which is why they run back to January 2025.

## Open decisions

These are defaults Claude Code will use unless you change them first.

- [ ] **Lookback window:** 180 days. Shorter (90) if your ICP closes faster.
- [ ] **Account fallback weight:** 1.0 (full credit). 0.5 is the conservative choice.
- [ ] **Post-opp touches:** included. Exclude them if the story is pure sourcing.
- [ ] **Webinar registrations:** excluded. Some teams count them at a lower weight.
- [ ] **Sales outreach in marketing views:** included as its own channel. Some CMOs want it hidden.
- [x] **Project name and license:** `multi-touch` (Python package and CLI `mta`), MIT.
- [x] **Dashboard hosting:** GitHub Pages static build from the public repo, synthetic data only (never publish real CRM data).
