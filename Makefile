# The commands for working on the app; run `make` to list them.
.DEFAULT_GOAL := help
.PHONY: help install env db migrate seed dev check lint test audit stop

RUN := uv run --frozen
ALEMBIC := $(RUN) alembic -c db/alembic.ini
ADDRESS = $(shell $(RUN) python -c 'from dotenv import dotenv_values as d; e = d(".env"); print("--host", e.get("API_HOST") or "127.0.0.1", "--port", e.get("API_PORT") or 8700)')

help:     ## list these
	@sed -n 's/^\([a-z]*\): .*## /\1	/p' Makefile | expand -t 12

install:  ## install the packages uv.lock names, and Python if need be
	uv sync --frozen

env:      ## write .env, with secrets of its own
	$(RUN) python scripts/make_env.py

db:       ## start the development database
	docker compose up -d --wait db

migrate:  ## bring the database up to date
	$(ALEMBIC) upgrade head

seed:     ## load the sample records into an empty database
	$(RUN) python scripts/seed.py

dev:      ## run the app, restarting it as files change
	$(RUN) uvicorn app.main:app --reload --reload-dir app $(ADDRESS) --no-server-header

check:    ## everything that must pass before a change is done
	bin/release check
	$(MAKE) lint test

lint:     ## style and types
	$(RUN) ruff check .
	$(RUN) ty check

test:     ## the tests, against a Postgres of their own
	docker compose --profile test up -d --wait test-db
	$(RUN) pytest -q

audit:    ## look for known vulnerabilities in the packages
	uv audit --preview-features audit-command

stop:     ## stop both databases; the development one keeps its data
	docker compose --profile test stop
