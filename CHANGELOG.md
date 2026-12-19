# Changelog

All notable changes to FastAPI Reference API.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).
Record every change under [Unreleased]; `bin/release` turns it into a dated release.
User-facing notes for each release are in `release_notes/`.

## [Unreleased]

## [0.1.0] - 2026-12-19

### Added

- An API for records driven by a spec for each kind: lists that are searched, sorted and paged, changes checked field by field, and messages for what the database refuses.
- Sign-in with a password or a passkey, 15-minute access tokens, refresh tokens that rotate, throttling, and signing out everywhere.
- Roles, checked in the services that the API and the website share, and an audit log of every change.
- An optional Jinja2 website over the same services, under a strict Content Security Policy.
- SQL migrations with a test that runs each up and down and compares the models, and a sample library to load.
- `bin/new-app`, which starts a new app from this one, with the website or without.
- nginx and systemd examples, and a script that deletes expired records daily.
- `docs/`: the architecture, the reasons for each choice, and how to move an existing project over.
- Versioning with `CHANGELOG.md`, `release_notes/` and `bin/release`.

## [0.0.0] - 2026-12-19

### Added

- The empty repository.

[Unreleased]: https://github.com/peterlharding/fastapi-reference-api/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/peterlharding/fastapi-reference-api/compare/v0.0.0...v0.1.0
[0.0.0]: https://github.com/peterlharding/fastapi-reference-api/releases/tag/v0.0.0
