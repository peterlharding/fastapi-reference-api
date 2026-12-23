"""The state behind signing in (app/auth)."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import BYTEA
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RefreshToken(Base):
    __tablename__ = "refresh_token"
    __table_args__ = (
        Index("refresh_token_user_id_idx", "user_id"),
        Index("refresh_token_family_idx", "family"),
        Index("refresh_token_expires_at_idx", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("application_user.id", ondelete="CASCADE"))
    family: Mapped[uuid.UUID]
    token_hash: Mapped[bytes] = mapped_column(BYTEA, unique=True)
    issued_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class SpentToken(Base):
    """A signed token that must not be accepted again: an access token ended by signing out, or a passkey challenge."""

    __tablename__ = "spent_token"
    __table_args__ = (Index("spent_token_expires_at_idx", "expires_at"),)

    jti: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    reason: Mapped[str]
    expires_at: Mapped[datetime]


class LoginAttempt(Base):
    __tablename__ = "login_attempt"
    __table_args__ = (
        UniqueConstraint("scope", "subject", name="login_attempt_scope_subject_key"),
        CheckConstraint("scope IN ('ip', 'user', 'refresh_ip', 'reset_ip', 'reset_email')",
                        name="login_attempt_scope_check"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    scope: Mapped[str]
    subject: Mapped[str]
    failure_count: Mapped[int] = mapped_column(server_default=text("0"))
    last_failure_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    locked_until: Mapped[datetime | None]


class PasswordReset(Base):
    """A link sent by email to set a new password (app/auth/reset.py)."""

    __tablename__ = "password_reset"
    __table_args__ = (
        Index("password_reset_user_id_idx", "user_id"),
        Index("password_reset_expires_at_idx", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("application_user.id", ondelete="CASCADE"))
    token_hash: Mapped[bytes] = mapped_column(BYTEA, unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Passkey(Base):
    __tablename__ = "passkey"
    __table_args__ = (Index("passkey_user_id_idx", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[int] = mapped_column(ForeignKey("application_user.id", ondelete="CASCADE"))
    credential_id: Mapped[bytes] = mapped_column(BYTEA, unique=True)
    public_key: Mapped[bytes] = mapped_column(BYTEA)
    sign_count: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    last_used_at: Mapped[datetime | None]
