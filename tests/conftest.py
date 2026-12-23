"""What the tests share.

They run the real app against a Postgres of their own (`make test` starts it).  It is migrated and given the sample
records once; each test then works inside a transaction that is rolled back, so none sees another's changes.  The
app's own commits only end savepoints within it.
"""

import os
from collections.abc import Iterator

from dotenv import dotenv_values

from app.core.version import ROOT
from tests.helpers import MAIL_DIR

# Before the app is imported, as it reads its settings then.  ENV_FILE keeps a developer's .env out of it.
os.environ.update({
    "ENV_FILE": "",
    "RELEASE": "test",
    "DB_HOST": "127.0.0.1",
    "DB_PORT": os.environ.get("TEST_DB_PORT") or dotenv_values(ROOT / ".env").get("TEST_DB_PORT") or "5471",
    "DB_NAME": "test",
    "DB_USER": "test",
    "DB_PASSWORD": "test",
    "APP_ORIGINS": "https://app.example.com",
    "JWT_SECRET": "only for the tests, and long enough",
    "AUTH_THROTTLE_FREE_ATTEMPTS": "3",
    "AUTH_THROTTLE_BASE_SECONDS": "60",
    "MAIL_FROM": "Tests <tests@example.com>",
    "MAIL_DIR": MAIL_DIR,
})

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.db.session import engine, get_db
from app.main import app
from app.models import Base
from tests.helpers import ORIGIN, PASSWORD, Api, sign_in


@pytest.fixture(scope="session", autouse=True)
def sample_database() -> None:
    from sample_data import load

    command.upgrade(Config(ROOT / "db" / "alembic.ini"), "head")
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with Session(engine) as db:
        db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        load(db, PASSWORD)
        db.commit()


@pytest.fixture
def connection() -> Iterator[Connection]:
    with engine.connect() as connection, connection.begin() as transaction:
        yield connection
        transaction.rollback()


def _session(connection: Connection) -> Session:
    return Session(connection, join_transaction_mode="create_savepoint", autoflush=False)


@pytest.fixture
def db(connection: Connection) -> Iterator[Session]:
    """The test's own view of the database."""
    with _session(connection) as session:
        yield session


@pytest.fixture
def client(connection: Connection) -> Iterator[TestClient]:
    """A browser on the app's origin, not signed in."""
    def get_test_db() -> Iterator[Session]:
        with _session(connection) as session:       # one for each request, as in the app
            yield session

    app.dependency_overrides[get_db] = get_test_db
    with TestClient(app, base_url=ORIGIN, follow_redirects=False, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def admin(client: TestClient) -> Api:
    return sign_in(client, "admin")


@pytest.fixture
def manager(client: TestClient) -> Api:
    return sign_in(client, "manager")


@pytest.fixture
def editor(client: TestClient) -> Api:
    return sign_in(client, "editor")


@pytest.fixture
def viewer(client: TestClient) -> Api:
    return sign_in(client, "viewer")
