"""Delete what is no longer of use: expired tokens, links and sessions, forgiven sign-in failures, and the audit log's
entries older than AUDIT_LOG_RETENTION_DAYS, if that is set.  Run it daily (deploy/app-prune.timer).

    uv run python scripts/prune.py [--dry-run]
"""

import argparse
from datetime import timedelta

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.orm import Session

import _path  # noqa: F401
from app.auth.tokens import now
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    AuditLog,
    Base,
    LoginAttempt,
    PasswordReset,
    RefreshToken,
    SpentToken,
    WebSession,  # website
)


def useless() -> list[tuple[type[Base], ColumnElement[bool]]]:
    settings, moment = get_settings(), now()
    forgiven = moment - timedelta(seconds=settings.auth_throttle_window_seconds)
    found: list[tuple[type[Base], ColumnElement[bool]]] = [
        (RefreshToken, RefreshToken.expires_at < moment),
        (SpentToken, SpentToken.expires_at < moment),
        (PasswordReset, PasswordReset.expires_at < moment),
        (LoginAttempt, (LoginAttempt.last_failure_at < forgiven)
         & or_(LoginAttempt.locked_until.is_(None), LoginAttempt.locked_until < moment)),
        (WebSession, WebSession.expires_at < moment),  # website
    ]
    if settings.audit_log_retention_days:
        found.append((AuditLog, AuditLog.created_at < moment - timedelta(days=settings.audit_log_retention_days)))
    return found


def prune(db: Session, dry_run: bool = False) -> dict[str, int]:
    """Delete them, or only count them.  The caller commits."""
    counts = {}
    for model, condition in useless():
        counts[model.__tablename__] = db.scalar(select(func.count()).select_from(model).where(condition)) or 0
        if not dry_run:
            db.execute(delete(model).where(condition))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Delete expired tokens, sessions and log entries.")
    parser.add_argument("--dry-run", action="store_true", help="only say how many there are")
    dry_run = parser.parse_args().dry_run
    with SessionLocal() as session:
        for table, count in prune(session, dry_run).items():
            print(f"{table}: {count} {'to delete' if dry_run else 'deleted'}")
        session.commit()
