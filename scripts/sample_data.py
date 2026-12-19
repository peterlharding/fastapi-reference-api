"""The sample records, the same as the React reference's sample API has.  All of it is made up."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.models import ApplicationUser, Author, Book, Loan

USERS = [("admin", "Ada"), ("manager", "Miles"), ("editor", "Edie"), ("viewer", "Vic")]

AUTHORS = [
    ("Marguerite Ashdown", "Australia", 1951, "Also writes as M. A. Down."),
    ("Tomasz Wierzba", "Poland", 1938, None),
    ("Ines Carvalhal", "Portugal", 1977, None),
    ("Ravi Subramaniyan", "India", 1964, None),
]

BOOKS = [   # the author is a place in the list above, from 1
    ("The Salt Road North", 1, "travel", 1984, "32.50", date(2019, 3, 4), False),
    ("A Field Guide to Quiet", 1, "science", 1997, "45.00", date(2020, 7, 19), True),
    ("Winter Ledger", 2, "fiction", 1969, "28.95", date(2018, 11, 2), False),
    ("The Clockmaker's Apprentices", 2, "history", 1975, "60.00", date(2018, 11, 2), False),
    ("Harbour of Small Lights", 3, "fiction", 2011, "24.99", date(2021, 1, 15), True),
    ("What the Tide Keeps", 3, "science", 2018, "39.95", date(2022, 5, 30), True),
    ("Seven Monsoons", 4, "fiction", 2003, "22.00", date(2019, 9, 9), True),
    ("The Railway Cartographer", 4, "history", 1992, "54.50", date(2023, 2, 11), True),
]

BORROWERS = ["Alma Reyes", "Boris Lindqvist", "Chidi Okonjo", "Dana Whitlock", "Emre Yalçın"]  # noqa: RUF001


def load(db: Session, password: str) -> None:
    """Add it all, to empty tables.  The caller commits."""
    hashed = hash_password(password)
    for name, first_name in USERS:
        db.add(ApplicationUser(username=name, first_name=first_name, last_name=name.capitalize(), role=name,
                               email=f"{name}@example.com", password_hash=hashed, is_active=True))
        db.flush()      # one at a time, for ids in this order
    authors = []
    for name, country, born, notes in AUTHORS:
        authors.append(Author(name=name, country=country, born=born, notes=notes))
        db.add(authors[-1])
        db.flush()
    books = []
    for title, author, genre, published, cost, acquired, in_print in BOOKS:
        books.append(Book(title=title, author_id=authors[author - 1].id, genre=genre, published=published,
                          replacement_cost=Decimal(cost), acquired=acquired, in_print=in_print))
        db.add(books[-1])
        db.flush()
    books[0].summary = ("Nine weeks on foot along a coast that the maps leave blank.\n\n"
                        "With photographs by the author.")
    for i in range(34):     # enough for a second page
        lent = date(2026, 9, 1) + timedelta(days=i * 3)
        db.add(Loan(book_id=books[i * 5 % 8].id, borrower=BORROWERS[i % 5], lent=lent, due=lent + timedelta(days=21),
                    returned=lent + timedelta(days=9 + i % 4 * 4) if i < 27 else None))
        db.flush()
