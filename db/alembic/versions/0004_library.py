"""The sample library."""

from pathlib import Path

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0004_library.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE loan, book, author;
    """)
