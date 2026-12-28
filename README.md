# multi-touch

Open-source multi-touch revenue attribution for B2B. A dbt + DuckDB project that joins marketing and sales touches to closed-won opportunities (Salesforce first, HubSpot next), splits each deal's revenue under eight attribution models, and shows how much the credit moves between them. Everything runs on free tiers.

**Live demo (synthetic data): https://ajgavhane.github.io/Multi-touch/**

The full spec is [docs/PLAN.md](docs/PLAN.md). Attribution splits credit; it does not prove that a channel caused revenue.

## Status

| Phase | Scope | State |
| --- | --- | --- |
| 0 | Scaffold: package, config, dbt project, CI | done |
| 1 | Synthetic data + canonical layer | done |
| 2 | Rule-based models | done |
| 3 | Dashboard (first public demo) | done |
| 4 | Salesforce adapter | next |
| 5 | Write-back with approval gate | — |
| 6 | HubSpot adapter | — |
| 7 | Markov + Shapley | — |

## Quickstart

Requires Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), make and Node 18+ (for the dashboard).

```bash
make demo      # everything below plus the dashboard, from scratch (about a minute)
make install   # locked environment
make test      # ruff, pytest, rules validation, dbt parse
make demo-data # generate synthetic CSVs and load them into data/warehouse.duckdb
make build     # dbt build: seeds, staging, canonical, intermediate, marts + tests
make golden    # hand-computed golden fixture through the same models
make dashboard # synthetic-data guard, then the Evidence site in dashboard/build
make dashboard-dev  # live-reloading dashboard on localhost
make help      # all targets
```

## Configuration

- `config/attribution_rules.yml`: every touchpoint rule and model parameter. Validated strictly (unknown keys are refused). `uv run mta rules-hash` prints its `rules_version`, which dbt stamps on every result row.
- `config/generator.yml`: synthetic data volumes, planted channel lifts and data-quality problems. `mta generate` also writes `ground_truth.json` with the planted answer.
- `.env.example`: CRM credentials for later phases. Copy to `.env`, which is gitignored.

The active source is a dbt var: `make build SOURCE_SYSTEM=salesforce`.

## Layout

```
config/    rules and generator settings
mta/       Python package and `mta` CLI
dbt/       dbt project (DuckDB target)
dashboard/ Evidence site: SQL sources and markdown pages
tests/     pytest
fixtures/  golden fixture: hand-computed expected shares
docs/      spec and design notes
```

Python `duckdb` is pinned below 2.0: the Evidence dashboard's DuckDB connector uses the 1.x Node client, which cannot open files written by DuckDB 2.x.

## Dashboard

Five pages, built by [Evidence](https://evidence.dev) from the dbt marts: model comparison (how far each channel's credit moves between models), channels (monthly credit, cost, ROI), campaigns, data quality, and methodology (every parameter rendered from the rules the build used).

The public site is rebuilt from synthetic data on every push to `main`. `mta assert-synthetic` runs before every dashboard build and refuses a warehouse holding anything else, so real CRM data never reaches GitHub Pages. To view your own data, run `make dashboard-dev` locally.

## License

MIT
