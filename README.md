# FastAPI Reference API

A reference FastAPI back end, with an optional Jinja2 website, to start new ones from.
It is a working app: sign-in with passwords and passkeys, links by email to set a forgotten password, roles, an audit log, and records to list, view, add, edit and delete, over a sample library of made-up books.
The [React reference](https://github.com/peterlharding/react-admin-reference) runs against it.

## Running it

It needs [uv](https://docs.astral.sh/uv/) and Docker.

```sh
make install env db migrate seed
make dev                  # http://localhost:8700
```

`make env` writes `.env` with secrets of its own, among them `SAMPLE_PASSWORD`.
Sign in with it as `admin`, `manager`, `editor` or `viewer`.
The API is under `/api/v1`, and described at `/docs`.

`make check` runs everything that must pass before a change is done: the versioning check, style, types and tests.
Run `make` to list the other commands.

## Starting a new app from it

```sh
bin/new-app ../stock-api "Stock API" "Serves the stock system" --port 8681 --db-port 5480
bin/new-app ../feeds-api "Feeds API" --api-only
```

This makes a new repository there with this app under its own name, at version 0.1.0, with the website or without.
Then replace the sample records with the app's own (`docs/ARCHITECTURE.md`, "How to"), and fill in the files in `deploy/` for its host.

To move an existing project towards it instead, see `docs/ADOPTING.md`.

## Reading further

* `docs/ARCHITECTURE.md` - how it is put together, how to extend it, its security and how to deploy it.
* `docs/decisions/` - why it is the way it is, a short page for each choice.
* `docs/PLAN.md` - what is done and what is next.
