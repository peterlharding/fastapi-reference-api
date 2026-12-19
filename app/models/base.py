"""What every model shares.

The SQL files in db/schema create the tables, through the migrations; these classes describe what is there, and a test
fails if the two differ (tests/test_migrations.py).
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Identity, Text, text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: TIMESTAMP(timezone=True), str: Text}  # noqa: RUF012


class Identified:
    """A row the API serves: every one has a numeric id."""

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True, sort_order=-1)


class Stamped:
    """When a row was made and last changed, and who by.

    A trigger keeps updated_at, and app/services/records.py the users.
    """

    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"), sort_order=90)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("application_user.id", ondelete="SET NULL"), sort_order=91)
    updated_at: Mapped[datetime] = mapped_column(server_default=text("now()"), sort_order=92)
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("application_user.id", ondelete="SET NULL"), sort_order=93)
