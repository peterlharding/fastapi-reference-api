"""The website's sessions."""

from pathlib import Path

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0005_web_session.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE web_session;
    """)
