"""Slowing down guessing: each failed sign-in past the first few locks its key for twice as long as the one before.

Failures count against the address and against the username, so that one address cannot try many accounts, nor many
addresses one account.  A lock ends by itself and a quiet spell forgives everything, so nobody can be locked out for
good by someone else's guesses.  The counts are in the database, for every worker to share.

The address is the one uvicorn gives.  Behind a proxy it must be told to trust that proxy's X-Forwarded-For
(deploy/app.service); the header is never read here, as any client can send it.
"""

import ipaddress
import math
from datetime import timedelta

from fastapi import Request
from sqlalchemy import case, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.tokens import now
from app.core.config import get_settings
from app.models import LoginAttempt
from app.services.problems import Throttled

type Key = tuple[str, str]      # the scope, as login_attempt_scope_check lists them, and its subject


def client_address(request: Request) -> str:
    """The client's address; for IPv6 its network, as one customer is given a whole /64 to pick addresses from."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host or "unknown"
    if address.version == 6 and not address.ipv4_mapped:
        return str(ipaddress.ip_network(f"{host.split('%')[0]}/64", strict=False))
    return str(address)


def check(db: Session, *keys: Key) -> None:
    """Refuse if any of the keys is locked."""
    locked = db.scalars(select(LoginAttempt.locked_until).where(
        or_(*((LoginAttempt.scope == scope) & (LoginAttempt.subject == subject) for scope, subject in keys)),
        LoginAttempt.locked_until > now())).all()
    waits = [(until - now()).total_seconds() for until in locked if until]
    if waits:
        raise Throttled(max(1, math.ceil(max(waits))))


def record_failure(db: Session, *keys: Key) -> None:
    """Count a failure against each key, and commit: it must hold though the request fails."""
    settings = get_settings()
    for scope, subject in keys:
        moment = now()
        idle = LoginAttempt.last_failure_at < moment - timedelta(seconds=settings.auth_throttle_window_seconds)
        # One statement, so that failures at the same moment are all counted.
        count = db.scalar(
            insert(LoginAttempt)
            .values(scope=scope, subject=subject, failure_count=1, last_failure_at=moment)
            .on_conflict_do_update(constraint="login_attempt_scope_subject_key", set_={
                "failure_count": case((idle, 1), else_=LoginAttempt.failure_count + 1),
                "last_failure_at": moment,
                "locked_until": case((idle, None), else_=LoginAttempt.locked_until),
            })
            .returning(LoginAttempt.failure_count)) or 1
        over = count - settings.auth_throttle_free_attempts
        if over > 0:
            # The power is capped so that a long attack cannot overflow it.
            wait = min(settings.auth_throttle_base_seconds * 2 ** min(over - 1, 30), settings.auth_throttle_max_seconds)
            db.execute(update(LoginAttempt).where(LoginAttempt.scope == scope, LoginAttempt.subject == subject)
                       .values(locked_until=moment + timedelta(seconds=wait)))
    db.commit()


def clear(db: Session, *keys: Key) -> None:
    """Forget the keys' failures, after a sign-in.  The caller commits."""
    for scope, subject in keys:
        db.execute(delete(LoginAttempt).where(LoginAttempt.scope == scope, LoginAttempt.subject == subject))
