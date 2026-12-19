from datetime import datetime

from sqlalchemy import BigInteger, Identity, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AuditLog(Base):
    """Who did what, written in the same transaction as the change itself."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("audit_log_reference_idx", "reference_type", "reference_id"),
        Index("audit_log_user_guid_idx", "user_guid"),
        Index("audit_log_created_at_idx", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    # Not a foreign key, as an entry outlives the user it names.
    user_guid: Mapped[str] = mapped_column(String(36))
    username: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    reference_type: Mapped[str] = mapped_column(String(64))
    reference_id: Mapped[int | None]
    description: Mapped[str] = mapped_column(server_default="")
