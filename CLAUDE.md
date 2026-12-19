# CLAUDE.md

## About this repository

The reference FastAPI back end that new ones are started from with `bin/new-app`, with a Jinja2 website or without.
This repository is public: nothing in it may name, describe or come from a client's system; its data is made up.
Improve a pattern here first, then carry it to the apps made from it.
Keep it small: what only one app needs belongs in that app.
Mark each line of code outside `app/web` that only the website needs with `# website`, and each such part of a document with `<!-- website -->`, so that `bin/new-app --api-only` can leave it out.

## Commands

```sh
make dev          # http://localhost:8700
make check        # versioning, style, types, tests: must all pass before a change is done
make test         # starts the tests' own database first
uv run pytest tests/test_auth.py -k cookie    # some of them
```

Read `docs/ARCHITECTURE.md` before changing how the app is put together.

## Rules

* A kind of record is a spec in `app/records/specs.py`, not routes of its own, unless it needs something the generic ones cannot do.
* Rules, roles and auditing belong in `app/services`, which takes the user who is asking; routes and pages only translate.
* A service refuses by raising a `Problem` (`app/services/problems.py`), never an `HTTPException`.
* The SQL in `db/schema` is the schema; change it with a new migration, never by editing one that has been released.
* Every time in the database is a `timestamptz`, and every time in the code has a zone.
* Never log, or send back, a password, token or request body.
* Test through HTTP against the real database, not with mocks.
* A choice with a reason worth keeping gets a page in `docs/decisions/`.
* Record every change under `[Unreleased]` in `CHANGELOG.md`, and what users would notice in `release_notes/next.md`.
  Never edit the version by hand: `bin/release` sets it.
