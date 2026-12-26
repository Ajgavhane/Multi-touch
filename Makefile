SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

UV ?= uv
SOURCE_SYSTEM ?= synthetic

export DO_NOT_TRACK := 1
export MTA_DUCKDB_PATH ?= $(CURDIR)/data/warehouse.duckdb

DBT := $(UV) run dbt
DBT_DIRS := --project-dir dbt --profiles-dir dbt
# rules_version is quoted so a hash like "123e45..." is not read as a number.
DBT_VARS = --vars "{source_system: $(SOURCE_SYSTEM), rules_version: '$$($(UV) run mta rules-hash)'}"

.PHONY: help install lint format pytest dbt-parse test build clean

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

build: ## dbt build (seeds, models, tests) for SOURCE_SYSTEM
	mkdir -p data
	$(DBT) build $(DBT_DIRS) $(DBT_VARS)

clean: ## Remove dbt artifacts and the local warehouse
	rm -rf dbt/target dbt/logs dbt/dbt_packages data
