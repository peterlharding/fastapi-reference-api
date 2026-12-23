# Moving an existing project over

A new project starts with `bin/new-app`.
An existing one has data, users and clients to keep, so bring it over a layer at a time.
After each step the project should be releasable.

## Two ways

* **A new shell, with the old code moved in.**
  Make an app with `bin/new-app`, then move tables and routes into it until the old one is empty.
  Best when the old project is small, or has little worth keeping besides its schema.
* **The old project, changed in place.**
  Take the steps below in order.
  Best when it is large or in use.

## The steps

1. **Tools.**
   `pyproject.toml` and `uv.lock` in place of `requirements.txt`, then `Makefile`, `compose.yaml`, ruff, ty and `bin/release`.
   Get `make check` passing before changing what the app does.
2. **Tests.**
   Copy `tests/conftest.py` and cover what the clients use, over HTTP, as it works today.
   These are what make the later steps safe.
3. **The schema under Alembic.**
   Dump the live schema as the first migration, and stamp the existing databases with it.
   Then copy `tests/test_migrations.py`, which will list where the models and the tables disagree.
4. **Settings and headers.**
   `app/core/config.py`, `app/core/headers.py` and `app/api/errors.py`.
   Let the new settings refuse to start on a copy of production's `.env` before production does.
5. **Sign-in.**
   See below.
6. **Services.**
   Move the rules out of the routes into `app/services`, one kind of record at a time, and give each a spec where it fits.
   Where clients rely on the old paths or field names, keep the old route and have it call the service.
7. **Pages**, if it has them.
   Move them into `app/web` one at a time, taking scripts and styles out of the HTML.
   Until the last is done, send the strict Content Security Policy as `Content-Security-Policy-Report-Only`.

## Sign-in

Add the tables in `0002_auth.sql`, and the columns in `0001_users.sql` that the project's own user table lacks.
Before adding the unique index on `lower(username)`, look for names that differ only in case.

**bcrypt passwords** are worth keeping: each user gets an argon2id hash at their next sign-in.
Add `bcrypt` to the packages, and to `app/auth/passwords.py`:

```python
import bcrypt


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash and password_hash.startswith("$2"):
        # bcrypt only ever used the first 72 bytes, and now refuses more.
        return bcrypt.checkpw(password.encode()[:72], password_hash.encode())
    ...


def needs_rehash(password_hash: str) -> bool:
    return password_hash.startswith("$2") or _hasher.check_needs_rehash(password_hash)
```

Take it out, and the package, when no hash in the table starts with `$2`.

**Clients** change last.
Run the old way of signing in beside the new one until the log shows nobody using it, then delete it.
A client id, secret or API key that was ever in an app or a repository should be replaced, not only removed.

## What to look for

Each of these has turned up in more than one older project.

| Look for | Because |
| --- | --- |
| Access tokens that last hours | A leaked one is good for as long |
| Passwords hashed with bcrypt, or anything older | See `docs/decisions/06-argon2.md` |
| Basic Auth, or a client secret inside an app | It can be read out of the app, and cannot be withdrawn from it |
| Roles stored, but not checked on each route | Every signed-in user can then do everything |
| Cookie sessions with no check of where a form came from | Another site can send it |
| `allow_credentials=True` in the CORS settings | Every allowed origin can act as the user |
| A reset link with its token in the query string, or one that works more than once | Query strings are in logs and Referer headers, and a link in an old email should not still open the account |
| `\| safe` in a template, or HTML built in a script | Text someone typed can run as script |
| Scripts and styles from a CDN, or inline | No Content Security Policy worth having is possible |
| Two routes that change the same table | One has usually missed a check the other has |
| Tables that only grow: tokens, sessions, logs | Nothing deletes them |
| uvicorn without `--forwarded-allow-ips` behind a proxy | Every client seems to have the proxy's address |
| Times without a zone | They are wrong for part of the year |
