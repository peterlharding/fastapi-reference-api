"""The migrations, on a database of their own: every step up and down, and the models they should match."""

import subprocess
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Engine, create_engine, text

from app.core.config import get_settings
from app.core.version import ROOT
from app.models import Base

INI = ROOT / "db" / "alembic.ini"
REVISIONS = [script.revision for script in reversed(list(ScriptDirectory.from_config(Config(INI)).walk_revisions()))]


@pytest.fixture(scope="module")
def scratch() -> Iterator[URL]:
    url = get_settings().database_url
    server = create_engine(url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS migrations"))
        connection.execute(text("CREATE DATABASE migrations"))
        yield url.set(database="migrations")
        connection.execute(text("DROP DATABASE migrations WITH (FORCE)"))
    server.dispose()


@pytest.fixture
def engine(scratch: URL) -> Iterator[Engine]:
    engine = create_engine(scratch)
    yield engine
    engine.dispose()


def move(scratch: URL, to: str) -> None:
    config = Config(INI)
    config.attributes["url"] = scratch
    (command.downgrade if to in ("base", "-1") else command.upgrade)(config, to)


def schema(scratch: URL) -> str:
    """The whole schema, as pg_dump in the test container writes it."""
    dump = subprocess.run(  # noqa: S603
        ["docker", "compose", "exec", "-T", "test-db", "pg_dump", "--schema-only", "--no-owner",  # noqa: S607
         "--exclude-table=alembic_version", "-U", "test", str(scratch.database)],
        cwd=ROOT, check=True, capture_output=True, text=True).stdout
    # pg_dump marks each dump with a random key.
    return "\n".join(line for line in dump.splitlines() if not line.startswith(("\\restrict", "\\unrestrict")))


def test_each_step_down_undoes_its_step_up(scratch: URL) -> None:
    move(scratch, "base")
    for revision in REVISIONS:
        before = schema(scratch)
        move(scratch, revision)
        after = schema(scratch)
        assert after != before
        move(scratch, "-1")
        assert schema(scratch) == before, f"{revision} leaves something behind"
        move(scratch, revision)
        assert schema(scratch) == after


def test_the_models_match_the_tables(scratch: URL, engine: Engine) -> None:
    move(scratch, "head")
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_server_default": True})
        assert compare_metadata(context, Base.metadata) == []


def test_every_foreign_key_has_an_index_and_every_table_its_trigger(scratch: URL, engine: Engine) -> None:
    move(scratch, "head")
    with engine.connect() as connection:
        # But for who made and changed a row, which nothing looks rows up by.
        bare = connection.scalars(text("""
            SELECT c.conname FROM pg_constraint c
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
            WHERE c.contype = 'f' AND a.attname NOT IN ('created_by_id', 'updated_by_id') AND NOT EXISTS (
                SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = a.attnum)""")).all()
        unstamped = connection.scalars(text("""
            SELECT table_name FROM information_schema.columns WHERE column_name = 'updated_at'
            AND table_schema = 'public' AND table_name NOT IN (
                SELECT event_object_table FROM information_schema.triggers)""")).all()
    assert bare == []
    assert unstamped == []
