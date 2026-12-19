"""Tokens, passkeys and failed sign-ins."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0002_auth.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE passkey, login_attempt, spent_token, refresh_token;
    """)
