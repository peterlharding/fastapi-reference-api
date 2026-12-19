"""The sample records: a small library."""

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identified, Stamped


class Author(Identified, Stamped, Base):
    __tablename__ = "author"
    __table_args__ = (Index("author_name_key", func.lower(text("name::text")), unique=True),)

    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(60))
    born: Mapped[int | None]
    notes: Mapped[str | None]


class Book(Identified, Stamped, Base):
    __tablename__ = "book"
    __table_args__ = (
        CheckConstraint("genre IN ('fiction', 'history', 'science', 'travel')", name="book_genre_check"),
        CheckConstraint("replacement_cost >= 0", name="book_replacement_cost_check"),
        Index("book_author_id_idx", "author_id"),
    )

    title: Mapped[str] = mapped_column(String(200))
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"))
    genre: Mapped[str | None] = mapped_column(String(16))
    published: Mapped[int | None]
    replacement_cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    acquired: Mapped[date | None]
    in_print: Mapped[bool] = mapped_column(server_default=text("true"))
    summary: Mapped[str | None]

    @property
    def cover_url(self) -> str:
        return f"/images/covers/{self.id}.svg"


class Loan(Identified, Stamped, Base):
    __tablename__ = "loan"
    __table_args__ = (
        CheckConstraint("due >= lent", name="loan_due_check"),
        CheckConstraint("returned >= lent", name="loan_returned_check"),
        Index("loan_book_id_idx", "book_id"),
    )

    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"))
    borrower: Mapped[str] = mapped_column(String(120))
    lent: Mapped[date]
    due: Mapped[date]
    returned: Mapped[date | None]
