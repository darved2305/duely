SHELL := /bin/bash
BACKEND := cd backend &&
PG := .data/postgres
PORT := 5544

.PHONY: help setup db migrate load up reset demo live-reset test test-all eval check stop

help: ## Show these commands
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup: ## Install everything and prepare the database (run once)
	@test -f .env || (cp .env.example .env && echo "Created .env. Add your GROQ_API_KEY to it.")
	$(BACKEND) uv sync -q
	cd frontend && pnpm install --silent && pnpm build
	@$(MAKE) --no-print-directory db migrate load

db: ## Start this project's own Postgres on port 5544
	@test -d $(PG) || (initdb -D $(PG) -U followup --auth=trust -E UTF8 > /dev/null && echo "Created a database in $(PG)")
	@pg_ctl -D $(PG) status > /dev/null || pg_ctl -D $(PG) -o "-p $(PORT) -k /tmp -h localhost" -l .data/postgres.log -w start > /dev/null
	@for name in followup followup_test; do psql -h localhost -p $(PORT) -U followup -d postgres -Atc "select 1 from pg_database where datname='$$name'" | grep -q 1 || createdb -h localhost -p $(PORT) -U followup $$name; done

migrate: ## Bring the database up to date
	@$(BACKEND) uv run followup migrate

load: ## Load the 43 invoices and start the clock on 22 December 2026
	@$(BACKEND) uv run followup load --start 2026-12-22T09:30:00 --seconds-per-day 60

up: db migrate ## Run the agent, the API and the pages at http://localhost:8010
	@./scripts/up.sh

reset: db ## Forget every email and decision, and load the invoices again
	@$(BACKEND) uv run followup reset
	@$(MAKE) --no-print-directory load

demo: ## Clear the data and fill the app with two weeks of work (needs make up running)
	@$(BACKEND) uv run followup reset --yes
	@$(BACKEND) uv run followup load --start 2026-12-15T09:30:00 --seconds-per-day 60
	@$(BACKEND) uv run followup demo

live-reset: ## Put the public copy back to the start of the demo
	@./scripts/reset-live.sh

test: db ## Fast tests: the rules, the checks and the parsing
	$(BACKEND) uv run pytest tests/unit -q
	cd frontend && pnpm -s test

test-all: test ## Every test, including the whole agent with real mail and Postgres
	$(BACKEND) uv run pytest tests/integration -q

eval: ## Grade the real Groq models against the answer key
	$(BACKEND) uv run python -m evals.run

check: ## Types and style
	$(BACKEND) uv run ruff check . && uv run ruff format --check . && uv run mypy
	cd frontend && pnpm -s lint && pnpm -s exec tsc --noEmit

stop: ## Stop this project's Postgres
	@pg_ctl -D $(PG) stop > /dev/null && echo "Stopped"
