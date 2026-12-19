# Versions come from what runs

**Choice.** `/instance-metadata` gives the version in `pyproject.toml` and the migration the database is at.

**Why.** Earlier projects kept both in a table that a release had to remember to update, and it was often wrong.
