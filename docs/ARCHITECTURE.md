# Architecture

One FastAPI app over one Postgres database.
It serves an API to other front ends, and can serve a website of its own.

## The stack

| What | With |
| --- | --- |
| Web | FastAPI on uvicorn, Python 3.14 |
| Database | Postgres 18, SQLAlchemy 2 (synchronous) with psycopg 3, Alembic running SQL files |
| Sign-in | PyJWT, argon2-cffi, py_webauthn |
<!-- website -->
| Website | Jinja2 and Bootstrap 5, with one small script for passkeys |
<!-- /website -->
| Tools | uv, ruff, ty, pytest on a Postgres of its own in Docker |

## Layout

* `app/identity.py` - the app's name, wherever it is shown.
* `app/core/` - settings, the version, the headers every response carries, and sending email.
* `app/records/` - every kind of record, as data: `spec.py` says what a spec holds, `specs.py` has them all, and `values.py` checks what is sent for them.
* `app/services/` - what the app does, whoever asks: reading and changing records with their role checks and audit entries, and the rules about users.
* `app/auth/` - signing in: passwords, passkeys, tokens, throttling, roles, and links to set a forgotten password.
* `app/api/` - the API: a thin layer that turns requests into calls on the above.
<!-- website -->
* `app/web/` - the website: the same thin layer, making pages instead of JSON.
<!-- /website -->
* `app/models/` and `app/db/` - the tables as SQLAlchemy sees them, and the session each request gets.
* `db/` - the schema's SQL and its migrations.
* `scripts/` - `make_env.py`, `seed.py`, `set_password.py` (also adds the first administrator) and `prune.py`.
* `deploy/` - the nginx site and the systemd units.

## A request's way through

1. `SecurityHeaders` and the allowed-hosts check see every request first (`app/main.py`).
2. A dependency finds who is asking: `CurrentUser` from the bearer token (`app/api/deps.py`).
<!-- website -->
   A page uses `PageUser`, from the session cookie (`app/web/session.py`).
<!-- /website -->
3. The route calls a service with that user.
   The service checks the role, makes the change, stamps the row with who made it, adds the audit entry and commits, all in one transaction.
4. A service that refuses raises a `Problem`, which `app/api/errors.py` answers: `{"detail": ...}`, with a 422 naming each field and what is wrong with it.

Each request has one database session.
Routes are plain `def`, so FastAPI runs them on threads and a slow query holds up nobody else.

## The API

It follows the [React reference's contract](https://github.com/peterlharding/react-admin-reference/blob/main/docs/API_CONTRACT.md), and adds:

* Lists take `q` to search, `sort` (a field's name, with `-` first for descending), `limit` and `offset`, and give the full count in `X-Total-Count`.
* `GET /health` answers 200 when the database does, for a monitor.

## How to

**Add a kind of record.**

1. Write its table as the next file in `db/schema`, with a migration that runs it and one line that undoes it.
   Name the constraints `<table>_<column>_key`, `_fkey` and `_check`, which is how a refusal finds its field.
2. Add its model to `app/models`, and to `app/models/__init__.py`.
3. Write its spec in `app/records/specs.py` and add it to `ALL`.

Its routes, their role checks and its audit entries follow, and the tests that go through every spec and table cover it.
<!-- website -->
So do its pages and its place in the menu.
<!-- /website -->
What its fields cannot say goes in a `Rules` class, as `app/services/users.py` does for users.

**Add an endpoint of another sort.**
Put the work in `app/services` and a route in `app/api`, and include its router in `app/main.py`.
Take `user: CurrentUser`; a test fails if a route outside its short list answers without a session.

<!-- website -->
**Add a page of another sort.**
Put a route in `app/web`, include its router in `app/web/site.py`, and extend `base.html`.
Take `user: PageUser`.
Nothing inline: styles go in `site.css` and scripts in files of their own, or the browser refuses them.

<!-- /website -->
**Change a table.**
Add a migration with the `ALTER` in it, and change the model to match; a test compares the two.

**Remove the sample records.**
Delete their specs, models, `0004_library` files, `app/api/covers.py` and their part of `scripts/sample_data.py`, and renumber what follows.
Do it before the first release, while no database has them.

## Security

* **Sessions.** A 15-minute access token, held in memory by the client, and a refresh token that works once and is stored as a hash.
  Using one again after a minute ends the whole sign-in, as someone else has a copy.
  A browser's is in an `HttpOnly`, `SameSite=Strict` cookie that only the app's own scripts can make use of.
<!-- website -->
* **The website's sessions** are separate: a random token in a `__Host-` cookie, with its hash in the database.
  Every form is refused unless the browser says it came from this site, so there are no CSRF tokens to forget.
<!-- /website -->
* **Passwords** are hashed with argon2id, and hashed again at sign-in when the settings have been raised.
* **Passkeys** must verify the user, and each challenge works once.
  Adding one needs the current password.
* **Guessing** is slowed by address and by username, with waits that double and end by themselves.
  An unknown username takes as long to refuse as a wrong password, and gets the same answer.
* **A forgotten password** is set again from a link sent by email, after the answer, which is the same whether or not the address is known.
  The link carries its token after `#`, so it is in no server's log, works once and for `PASSWORD_RESET_MINUTES`, and using it ends every session.
  Asking is slowed by address and by email address.
  Without email set up, an administrator sets a new one with `scripts/set_password.py`.
* **Roles** are viewer, editor, manager and admin, each able to do what the one before can.
  They are read from the database on every request, so a change counts at once.
  There is always at least one active administrator.
* **Signing out everywhere**, a new password, and making an account inactive end its sessions at once.
* **Settings** that would make a staging or production release unsafe stop it from starting (`app/core/config.py`).
* **The audit log** says who did what to which record, and which fields changed, but not their values.
* **Logs and errors** never hold a password or token: a 422 says what is wrong without repeating what was sent.
* **Packages** are locked with their hashes, and none less than a week old is taken.
  `make audit` looks for known vulnerabilities.

## Deploying

The app runs under systemd (`deploy/app.service`) behind nginx.

* With a React app, that app's nginx site serves it and passes `/api` and `/images` here, so both share one origin.
* On a host of its own, use `deploy/nginx/site.conf.example`.

For a first release on a server:

1. Create the database and its user, and write `.env` from `.env.example` with `RELEASE=prod`, `APP_ORIGINS` and secrets of its own (`openssl rand -base64 48`).
   Leave out `COOKIE_SECURE`, `API_DOCS`, `SAMPLE_PASSWORD`, `TEST_DB_PORT` and `MAIL_DIR`.
   For links to set a forgotten password, set `MAIL_FROM` and the `SMTP_` settings that `app/core/config.py` lists.
2. `uv sync --frozen --no-dev`, then `.venv/bin/alembic -c db/alembic.ini upgrade head`.
3. Add the first administrator: `.venv/bin/python scripts/set_password.py --help`.
4. Install the units in `deploy/`, and enable the service and the timer.

Only nginx may reach the port, and it must set `X-Forwarded-For` itself, as both examples do: failed sign-ins are counted by address.

## Versioning

`pyproject.toml` holds a semantic version (`version`).

* Record every change under `[Unreleased]` in `CHANGELOG.md`.
* Add user-facing notes for the next release to `release_notes/next.md`.
* `bin/release check` verifies the version, changelog, release notes and tags agree.
* `bin/release patch|minor|major` bumps the version, dates the changelog, moves the notes to `release_notes/vX.Y.Z.md`, then commits and tags. It never pushes.
