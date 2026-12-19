"""Signed tokens: access tokens, and passkey challenges.

Both are JWTs with the same key, told apart by their audience, so one can never pass as the other.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import SpentToken

ALGORITHM = "HS256"
Audience = Literal["access", "passkey"]


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class Claims:
    jti: uuid.UUID
    subject: str
    issued_at: datetime
    expires_at: datetime
    nonce: str


def now() -> datetime:
    return datetime.now(UTC)


def sign(audience: Audience, subject: str, lifetime: timedelta, nonce: str = "") -> str:
    issued = now()
    claims = {
        "aud": audience, "sub": subject, "jti": str(uuid.uuid4()),
        # With its fraction, to compare exactly with the moment a user's sessions were ended.
        "iat": issued.timestamp(), "exp": issued + lifetime,
        **({"nonce": nonce} if nonce else {}),
    }
    return jwt.encode(claims, get_settings().jwt_secret.get_secret_value(), ALGORITHM)


def read(audience: Audience, token: str) -> Claims:
    try:
        claims = jwt.decode(token, get_settings().jwt_secret.get_secret_value(), [ALGORITHM], audience=audience,
                            options={"require": ["aud", "sub", "jti", "iat", "exp"]})
        return Claims(uuid.UUID(claims["jti"]), claims["sub"], datetime.fromtimestamp(claims["iat"], UTC),
                      datetime.fromtimestamp(claims["exp"], UTC), claims.get("nonce", ""))
    except (jwt.InvalidTokenError, ValueError, TypeError) as error:
        raise InvalidToken from error


def new_nonce() -> str:
    return secrets.token_urlsafe(32)


def spend(db: Session, claims: Claims, reason: str) -> bool:
    """Make sure the token is never accepted again.  False if it had been spent already.  The caller commits."""
    added = db.execute(insert(SpentToken).values(jti=claims.jti, reason=reason, expires_at=claims.expires_at)
                       .on_conflict_do_nothing().returning(SpentToken.jti))
    return added.first() is not None


def is_spent(db: Session, claims: Claims) -> bool:
    return db.get(SpentToken, claims.jti) is not None
