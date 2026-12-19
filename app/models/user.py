import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identified, Stamped


class ApplicationUser(Identified, Stamped, Base):
    __tablename__ = "application_user"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'editor', 'manager', 'admin')", name="application_user_role_check"),
        Index("application_user_username_key", func.lower(text("username::text")), unique=True),
    )

    # How the user is known outside the database: in tokens, to passkeys and in the audit log.
    guid: Mapped[uuid.UUID] = mapped_column(unique=True, server_default=text("gen_random_uuid()"))
    username: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    first_name: Mapped[str | None] = mapped_column(String(32))
    last_name: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), server_default="viewer")
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    last_login_date: Mapped[datetime | None]

    # Every session and token issued before this is over.
    tokens_revoked_before: Mapped[datetime | None]
