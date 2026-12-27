SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

UV ?= uv
SOURCE_SYSTEM ?= synthetic

export DO_NOT_TRACK := 1
export MTA_DUCKDB_PATH ?= $(CURDIR)/data/warehouse.duckdb

DBT := $(UV) run dbt
DBT_DIRS := --project-dir dbt --profiles-dir dbt
SYNTHETIC_DIR := data/synthetic
# Source system, rules_version and the full validated rules file, as one JSON object.
DBT_VARS = --vars "$$($(UV) run mta dbt-vars --source-system $(SOURCE_SYSTEM))"

.PHONY: help install lint format pytest dbt-parse test generate load demo-data build golden clean

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install the locked Python environment
	$(UV) sync --locked

lint: ## Ruff lint and format check
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format: ## Apply ruff fixes and formatting
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

pytest: ## Python tests
	$(UV) run pytest

dbt-parse: ## Validate the rules file and parse the dbt project
	$(UV) run mta validate-config
	$(DBT) parse $(DBT_DIRS) $(DBT_VARS)

test: lint pytest dbt-parse ## Everything CI runs

generate: ## Write the synthetic dataset to data/synthetic
	$(UV) run mta generate --out $(SYNTHETIC_DIR)

load: ## Load data/synthetic into the warehouse's raw_synthetic schema
	$(UV) run mta load --input $(SYNTHETIC_DIR) --warehouse $(MTA_DUCKDB_PATH)

demo-data: generate load ## generate + load

build: ## dbt build (seeds, models, tests) for SOURCE_SYSTEM
	mkdir -p data
	$(DBT) build $(DBT_DIRS) $(DBT_VARS)

GOLDEN_DIR := fixtures/golden
GOLDEN_WORK := $(CURDIR)/data/golden

golden: ## Run the golden fixture through dbt and compare with its expected.csv
	mkdir -p $(GOLDEN_WORK)
	$(UV) run mta load --input $(GOLDEN_DIR) --warehouse $(GOLDEN_WORK)/golden.duckdb
	MTA_DUCKDB_PATH=$(GOLDEN_WORK)/golden.duckdb $(DBT) build $(DBT_DIRS) \
		--target-path $(GOLDEN_WORK)/target \
		--vars "$$($(UV) run mta dbt-vars --config $(GOLDEN_DIR)/attribution_rules.yml --golden-expected $(GOLDEN_DIR)/expected.csv)"

clean: ## Remove dbt artifacts and the local warehouse
	rm -rf dbt/target dbt/logs dbt/dbt_packages data
