"""The users, and the trigger every table uses."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0001_users.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE application_user;
        DROP FUNCTION set_updated_at();
    """)
