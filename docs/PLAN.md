# Plan

The goal is one public repository that new APIs, and APIs with a website, start from, and that existing ones can move towards.

## Steps

| Step | Status |
| --- | --- |
| 1. Skeleton, settings, health check, versioning | Done |
| 2. Database, migrations and sample data | Done |
| 3. Sign-in, refresh, throttling, roles and passkeys | Done |
| 4. Record routes, auditing and pruning; the React reference run against it | Done |
| 5. The Jinja2 website | Done |
| 6. `bin/new-app`, and the nginx and systemd examples | Done |
| 7. A guide for moving existing projects over (`docs/ADOPTING.md`) | Done |
| Release v0.1.0 | Next |

## Later

* Uploads: pictures stored on disk with thumbnails, checked by content, as a kind of field.
* Email, for resetting a forgotten password; until then an administrator sets a new one.
* Continuous integration that runs `make check`.
* The nginx and systemd examples, tried on a real server.

## Choices

Each has a page in `docs/decisions/`.
