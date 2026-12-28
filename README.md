# multi-touch

Open-source multi-touch revenue attribution for B2B, built on dbt + DuckDB. It joins marketing and sales touches to closed-won deals, splits each deal's revenue across channels and campaigns under several attribution models, and shows how much the answer changes depending on the model you pick.

**Live demo (synthetic data): https://ajgavhane.github.io/Multi-touch/**

Everything runs locally on free tools: no warehouse bill, no SaaS seat. Attribution splits credit; it does not prove that a channel caused revenue.

This README is for people who want to work on the project. The full spec, with every rule and the reasoning behind it, is [docs/PLAN.md](docs/PLAN.md).

## Where the project is

| Phase | Scope | State |
| --- | --- | --- |
| 0 | Scaffold: package, config, dbt project, CI | done |
| 1 | Synthetic data generator + canonical layer | done |
| 2 | Six rule-based models (first, last, linear, time decay, U, W) | done |
| 3 | Evidence dashboard on GitHub Pages | done |
| 4 | Salesforce adapter | **next** |
| 5 | CRM write-back behind an approval gate | open |
| 6 | HubSpot adapter | open |
| 7 | Data-driven models: Markov and Shapley | open |

Each phase has a pass/fail gate in [docs/PLAN.md, "Build phases"](docs/PLAN.md#build-phases). A phase is done when its gate passes in CI.

## Get running (about a minute)

You need Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), make, and Node 18+ for the dashboard.

```bash
git clone https://github.com/Ajgavhane/Multi-touch.git
```

```bash
cd Multi-touch && make demo
```

`make demo` installs both locked environments, generates synthetic CRM data, loads it into `data/warehouse.duckdb`, runs every dbt model and test, and builds the dashboard into `dashboard/build`. To browse it with live reload:

```bash
make dashboard-dev
```

`make help` lists every target. Ones you'll use most:

| Target | What it does |
| --- | --- |
| `make test` | ruff, pytest, rules validation, dbt parse. Run before every push. |
| `make build` | dbt build: seeds, models and all data tests |
| `make golden` | runs the hand-computed golden fixture through the same models |
| `make dashboard` | synthetic-data guard, then the static site |
| `make clean` | removes the warehouse, dbt artifacts and the site build |

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs `make test`, `build`, `golden` and `dashboard` on every PR. If they pass locally, they pass in CI.

## How data flows

```
CRM extract or synthetic CSVs
  └─ raw_<source>            all VARCHAR, exactly as extracted       mta load
     └─ staging/<source>     typed, renamed, one model per entity    dbt
        └─ canonical         7 tables, one contract for every CRM    dbt (enforced contracts)
           └─ intermediate   identity, window, dedupe, milestones    dbt
              └─ marts       fct_attribution + aggregates + DQ       dbt
                 └─ dashboard/  Evidence site                        npm run sources/build
```

The design rule: **only `staging/<source>` knows about a specific CRM.** Everything from `canonical` down is source-agnostic, so a new CRM is a new staging folder and nothing else.

**Every rule and model parameter lives in [config/attribution_rules.yml](config/attribution_rules.yml).** `mta dbt-vars` validates it and hands it to dbt as one var; SQL reads values with the `rule('a.b')` macro. Results are stamped with `rules_version`, a hash of that file, so every number can be traced to the rules that produced it.

## Map of the code

| Path | What's there |
| --- | --- |
| `config/attribution_rules.yml` | touch rules and model parameters (strictly validated: unknown keys fail) |
| `config/generator.yml` | synthetic data volumes, planted channel lifts and data-quality problems |
| `mta/cli.py` | the `mta` CLI: `validate-config`, `rules-hash`, `dbt-vars`, `generate`, `load`, `assert-synthetic` |
| `mta/config.py` | rules schema and validation |
| `mta/generator/` | synthetic CRM generator (accounts, contacts, campaigns, deals, touches, outcomes) |
| `mta/load.py` | loads CSVs into `raw_synthetic` |
| `mta/publish_guard.py` | refuses to publish a dashboard built from non-synthetic data |
| `dbt/models/staging/synthetic/` | the reference adapter; copy its shape for a new CRM |
| `dbt/models/canonical/` | the 7-table contract (`_models.yml` holds the enforced column types) |
| `dbt/models/intermediate/` | touchpoint rules R1–R6 and per-touch model shares |
| `dbt/models/marts/` | `fct_attribution`, `agg_channel_credit`, `agg_campaign_credit`, `dq_attribution_health`, `rules_applied` |
| `dbt/macros/attribution/models.sql` | one macro per attribution model |
| `dbt/seeds/channel_map.csv` | campaign type / UTM medium → channel taxonomy |
| `dbt/tests/` | singular tests: credit reconciles, shares in range, window respected, golden fixture, DQ thresholds |
| `fixtures/golden/` | 6 hand-built deals with hand-computed expected shares ([worked arithmetic](fixtures/golden/README.md)) |
| `dashboard/sources/warehouse/*.sql` | queries the site extracts from the warehouse (aggregates only) |
| `dashboard/pages/*.md` | the five dashboard pages |
| `tests/` | pytest: config, generator, loader, publish guard, end-to-end pipeline, golden |

## Common changes

**Map a new campaign type or UTM medium to a channel.** Add a row to `dbt/seeds/channel_map.csv`. Anything unmapped lands in the `unmapped` channel and shows up on the Data quality page.

**Change a rule or parameter.** Edit `config/attribution_rules.yml` and run `make build`. The `rules_version` changes, and the dashboard's Methodology page picks up the new values automatically. Never hard-code a parameter in SQL or a page; read it with `rule()` in dbt or from `marts.rules_applied` in the dashboard.

**Add a rule-based model.**
1. Write a `credit_<name>()` macro in `dbt/macros/attribution/models.sql`.
2. Add it to the dict in `dbt/models/intermediate/int_attribution_shares.sql` and to `attribution_model_names()`; compilation fails if the two disagree.
3. If it has parameters, add them under `models:` in the rules file and to the schema in `mta/config.py`.
4. Add the model name to the `accepted_values` lists in the `_models.yml` files.
5. Add its expected shares to `fixtures/golden/expected.csv` (show the arithmetic in the fixture README).
6. Add a row to `dashboard/sources/warehouse/models.sql` so the pages label it.

**Add a CRM adapter (Salesforce and HubSpot are the open ones).**
1. Extract, then inspect the real schema and record it under `docs/` before writing SQL. Don't guess field names.
2. Load it into `raw_<source>` as VARCHAR.
3. Add `dbt/models/staging/<source>/` with the same seven entities as `staging/synthetic/`.
4. Add `<source>` to the `supported` list in `dbt/macros/canonical.sql`.
5. Run `make build SOURCE_SYSTEM=<source>`. The canonical contracts and data tests tell you what's still wrong.

**Add or change a dashboard page.** Add a query in `dashboard/sources/warehouse/` and a page in `dashboard/pages/`, then run `make dashboard-dev`. Keep source queries aggregated: no emails, names or person-level rows.

## Rules for contributions

- **Follow the spec.** Touchpoint and model logic must match [docs/PLAN.md](docs/PLAN.md). If a rule is ambiguous, open an issue before inventing one.
- **Every logic change comes with a test.** Change a model and you also change the golden fixture; a new rule gets a dbt test or pytest.
- **Never publish real data.** The public site is built from synthetic data only, and `mta assert-synthetic` enforces it. Don't commit extracts, `.env` or warehouses (`.gitignore` covers them).
- **Never write to a CRM directly.** Write-back (phase 5) goes through a reviewed plan and `mta writeback apply --confirm` only.
- **Pin versions.** Python deps are locked in `uv.lock` and npm deps in `dashboard/package-lock.json`. Keep Python `duckdb` below 2.0: the dashboard's DuckDB connector uses the 1.x Node client, which can't open files written by DuckDB 2.x.
- **Workflow.** Branch, run `make test`, open a PR. One phase or one concern per PR; CI must be green.

## Open work

- **Phase 4, Salesforce:** extraction for standard objects (Account, Contact, Lead, Campaign, CampaignMember, Opportunity, OpportunityContactRole, Task, Event), the schema written up in `docs/`, `staging/salesforce`. Gate: won revenue matches the synthetic run.
- **Phase 6, HubSpot:** same shape as Salesforce. Gate: every dbt test passes on HubSpot data.
- **Phase 7, Markov and Shapley:** `mta/datadriven`. `mta generate` already writes `ground_truth.json` with the planted channel lifts; the gate is that the top 3 channels match it.
- **Dashboard:** show the planted lifts from `ground_truth.json` next to each model's ranking, so visitors can see which model gets closest.
- **Generator:** campaign names can repeat when two campaigns share a channel, topic and quarter. The dashboard shows IDs to tell them apart, but unique names would read better.

## License

MIT
