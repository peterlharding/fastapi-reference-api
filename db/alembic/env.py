"""Alembic's environment: the app's own settings and models, so migrations cannot run against another database."""

import sys
from logging.config import fileConfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from alembic import context  # noqa: E402
from sqlalchemy import create_engine, pool  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.models import Base  # noqa: E402

config = context.config

# Not when the tests or a script run it: they have logging of their own.
if config.config_file_name and config.cmd_opts:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    context.configure(url=get_settings().database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    # The tests give a database of their own to move up and down (tests/test_migrations.py).
    engine = create_engine(config.attributes.get("url") or get_settings().database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
