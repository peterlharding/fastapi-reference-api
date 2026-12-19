"""The audit log."""

from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0003_audit_log.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE audit_log;
    """)
