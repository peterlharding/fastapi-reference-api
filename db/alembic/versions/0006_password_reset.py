"""Setting a new password from a link sent by email."""

from pathlib import Path

from alembic import op

revision = "0006"
down_revision = "0005"  # 0004 in an app made without the website, which has no 0005
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def upgrade() -> None:
    op.execute((SCHEMA / "0006_password_reset.sql").read_text())


def downgrade() -> None:
    op.execute("""
        DROP TABLE password_reset;
        DELETE FROM login_attempt WHERE scope IN ('reset_ip', 'reset_email');
        ALTER TABLE login_attempt
            DROP CONSTRAINT login_attempt_scope_check,
            ADD CONSTRAINT login_attempt_scope_check CHECK (scope IN ('ip', 'user', 'refresh_ip'));
    """)
