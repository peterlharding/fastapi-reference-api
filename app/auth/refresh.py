"""Refresh tokens: what keeps a user signed in between short-lived access tokens.

Each is 256 random bits, stored only as a hash, and works once: using it gives its replacement, in the same family,
one family per sign-in.  One used twice has been copied, and as there is no telling by whom, the whole family ends.
The exception is a short leeway, for a client that never got the answer and tries again.
"""

import hashlib
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.tokens import now
from app.core.config import get_settings
from app.models import ApplicationUser, RefreshToken
from app.services.problems import NotSignedIn


def digest(token: str) -> bytes:
    # A fast hash is enough: unlike a password, the token cannot be guessed.
    return hashlib.sha256(token.encode()).digest()


def issue(db: Session, user: ApplicationUser, family: uuid.UUID | None = None) -> str:
    """A new token, in a new family unless it replaces one.  The caller commits."""
    token = secrets.token_urlsafe(32)
    issued = now()
    db.add(RefreshToken(user_id=user.id, family=family or uuid.uuid4(), token_hash=digest(token), issued_at=issued,
                        expires_at=issued + timedelta(days=get_settings().refresh_token_ttl_days)))
    return token


def exchange(db: Session, token: str) -> tuple[ApplicationUser, str]:
    """Spend a token for its user and its replacement, and commit."""
    moment = now()
    # Locked, so that two requests with the same token cannot both find it unused.
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest(token)).with_for_update())
    if row is None:
        raise NotSignedIn("Invalid refresh token")
    if row.revoked_at:
        raise NotSignedIn("Refresh token has been revoked")
    if row.expires_at <= moment:
        raise NotSignedIn("Refresh token has expired")
    if row.used_at and moment - row.used_at > timedelta(seconds=get_settings().refresh_reuse_leeway_seconds):
        _end_family(db, row.family)
        db.commit()     # though the request fails
        raise NotSignedIn("Refresh token was already used; sign in again")
    user = db.get_one(ApplicationUser, row.user_id)
    if not user.is_active:
        raise NotSignedIn("Account is not active")
    if user.tokens_revoked_before and row.issued_at < user.tokens_revoked_before:
        raise NotSignedIn("Refresh token has been revoked")
    row.used_at = row.used_at or moment
    replacement = issue(db, user, row.family)
    db.commit()
    return user, replacement


def end(db: Session, token: str, user: ApplicationUser | None) -> None:
    """End a token's family, unless it is someone else's than the user given.  The caller commits."""
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest(token)))
    if row and (user is None or row.user_id == user.id):
        _end_family(db, row.family)


def _end_family(db: Session, family: uuid.UUID) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.family == family, RefreshToken.revoked_at.is_(None))
               .values(revoked_at=now()))
