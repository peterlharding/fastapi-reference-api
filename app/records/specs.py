"""Every kind of record.

A new kind is its table (a migration in db/, a model in app/models) and a spec here; its API routes, its pages and
its place in the menu follow.
"""

from datetime import date

from app.auth.roles import Access, Role
from app.models import ApplicationUser, Author, Book, Loan
from app.records.spec import Field, RecordSpec, Related
from app.services.users import UserRules

LIBRARY = Access(read=Role.VIEWER, write=Role.EDITOR, delete=Role.MANAGER)


def today() -> date:
    """The server's date, so set its time zone (deploy/app.service) to the users' own."""
    return date.today()  # noqa: DTZ011


books = RecordSpec(
    route="books", title="Books", noun="book", nouns="books", model=Book, access=LIBRARY, label="title", sort="title",
    fields=(
        Field("title", "Title", required=True, max=200),
        Field("author_id", "Author", "ref", ref="authors", required=True),
        Field("genre", "Genre", "choice", choices=("fiction", "history", "science", "travel")),
        Field("published", "Published", "int", minimum=1400, maximum=2100),
        Field("replacement_cost", "Replacement cost", "money"),
        Field("acquired", "Acquired", "date", default=today),
        Field("in_print", "In print", "bool", default=True),
        Field("summary", "Summary", "area", listed=False),
        Field("cover_url", "Cover", "image", listed=False),
        Field("updated_at", "Updated", "datetime", listed=False),
    ),
    related=(Related("loans", "Loans", "book_id", ("borrower", "lent", "due", "returned")),),
)

authors = RecordSpec(
    route="authors", title="Authors", noun="author", nouns="authors", model=Author, access=LIBRARY, label="name",
    sort="name",
    fields=(
        Field("name", "Name", required=True, max=120),
        Field("country", "Country", max=60),
        Field("born", "Born", "int", minimum=1300, maximum=2100),
        Field("notes", "Notes", "area", listed=False),
    ),
    related=(Related("books", "Books", "author_id", ("title", "published", "replacement_cost"),
                     total="replacement_cost"),),
)

loans = RecordSpec(
    route="loans", title="Loans", noun="loan", nouns="loans", model=Loan, access=LIBRARY, sort="-lent",
    fields=(
        Field("book_id", "Book", "ref", ref="books", required=True),
        Field("borrower", "Borrower", required=True, max=120),
        Field("lent", "Lent", "date", required=True, default=today),
        Field("due", "Due", "date", required=True),
        Field("returned", "Returned", "date"),
    ),
    checks={
        "loan_due_check": ("due", "Must not be before the day it was lent"),
        "loan_returned_check": ("returned", "Must not be before the day it was lent"),
    },
)

users = RecordSpec(
    route="users", title="Users", noun="user", nouns="users", model=ApplicationUser,
    access=Access(read=Role.ADMIN, write=Role.ADMIN, delete=Role.ADMIN), label="username", sort="username",
    password=True, rules=UserRules(),
    fields=(
        Field("username", "Username", required=True, max=32),
        Field("first_name", "First name", max=32),
        Field("last_name", "Last name", max=32),
        Field("email", "Email", max=255),
        Field("role", "Role", "choice", choices=tuple(role.value for role in Role), required=True,
              default=Role.VIEWER.value),
        Field("is_active", "Active", "bool", default=True),
        Field("last_login_date", "Last sign-in", "datetime"),
    ),
)

ALL = (loans, books, authors, users)
BY_ROUTE = {spec.route: spec for spec in ALL}
