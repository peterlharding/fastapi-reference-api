"""What the app needs to know about a kind of record.

One RecordSpec gives a kind of record its API routes (app/api/records.py) and its pages (app/web/records.py): its
fields and what they take, who may do what with it, and the lists of other records it has.  The React reference has
the same idea in src/records/spec.ts.
"""

import dataclasses
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from sqlalchemy.orm import Session

from app.auth.roles import Access
from app.models import ApplicationUser

# How a field is checked, shown and edited:
#   text, area   a line or a box of text
#   int, money   a whole number; an amount with cents
#   date         a calendar date
#   datetime     a moment; never edited
#   bool         yes or no
#   choice       one of `choices`
#   ref          the id of a record of the kind `ref`, chosen by its label
#   image        a picture's path on this origin; never edited
type Kind = Literal["text", "area", "int", "money", "date", "datetime", "bool", "choice", "ref", "image"]


@dataclass(frozen=True)
class Field:
    name: str                               # the column's, and the API's
    label: str
    kind: Kind = "text"
    required: bool = False
    listed: bool = True                     # a column of the list
    max: int | None = None                  # the most characters of a text
    minimum: int | None = None              # of an int
    maximum: int | None = None
    choices: tuple[str, ...] = ()
    ref: str | None = None                  # the other kind's route, e.g. "authors"
    default: Any = None                     # a new record's starting value, or a function that gives it

    def initial(self) -> Any:
        return self.default() if callable(self.default) else self.default


@dataclass(frozen=True)
class Related:
    """A record's own list of another kind: an author's books are the books whose author_id is the author's."""

    route: str                              # the other kind's route, and the end of the path: /authors/7/books
    title: str
    column: str                             # the other kind's column that holds this record's id
    fields: tuple[str, ...]                 # what the website's list shows of them
    total: str | None = None                # a money field to add up under it


class Rules(Protocol):
    """What a kind of record needs beyond its fields.  Both run inside the change's transaction."""

    def before_write(self, db: Session, actor: ApplicationUser, row: Any, values: dict[str, Any]) -> None:
        """Check or change the values about to be set on the row, which is new when it has no id."""

    def before_delete(self, db: Session, actor: ApplicationUser, row: Any) -> None:
        """Refuse a deletion that the database would allow."""


@dataclass(frozen=True)
class RecordSpec:
    route: str                              # "books": /api/v1/books and /books
    title: str                              # "Books"
    noun: str                               # "book"
    nouns: str                              # "books"
    model: type[Any]
    access: Access
    fields: tuple[Field, ...]
    label: str | None = None                # the column that names one; "Loan 7" without
    sort: str = "id"                        # the list's order, unless asked for another; "-lent" for newest first
    related: tuple[Related, ...] = ()
    password: bool = False                  # takes a password: needed to add one, optional after
    rules: Rules | None = None
    # What a CHECK constraint across fields means: its name, and the field and message to show.
    checks: dict[str, tuple[str, str]] = dataclasses.field(default_factory=dict)

    @property
    def editable(self) -> list[Field]:
        return [f for f in self.fields if f.kind not in ("datetime", "image")]

    def field(self, name: str) -> Field:
        return next(f for f in self.fields if f.name == name)

    def heading(self, row: Any) -> str:
        return str(getattr(row, self.label)) if self.label else f"{self.noun.capitalize()} {row.id}"
