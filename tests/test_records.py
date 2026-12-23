"""The record routes, which every kind of record shares."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.main import app
from app.models import ApplicationUser, AuditLog, Book
from app.records.specs import ALL
from tests.helpers import PASSWORD, Api, authenticate, messages, sign_in

BOOK = {"title": "A New Book", "author_id": 2, "genre": "travel", "published": 2020, "replacement_cost": 12.5,
        "acquired": "2026-01-02", "in_print": True, "summary": None}
USER = {"username": "newcomer", "role": "viewer", "is_active": True, "password": PASSWORD}


# ----- Reading


def test_a_record_has_what_its_spec_names(viewer: Api) -> None:
    book = viewer("GET", "/books/1").json()
    assert book.pop("updated_at").endswith("Z")
    assert book == {
        "id": 1, "title": "The Salt Road North", "author_id": 1, "genre": "travel", "published": 1984,
        "replacement_cost": 32.5, "acquired": "2019-03-04", "in_print": False, "cover_url": "/images/covers/1.svg",
        "summary": "Nine weeks on foot along a coast that the maps leave blank.\n\nWith photographs by the author."}


def test_a_password_or_its_hash_never_gets_out(admin: Api) -> None:
    response = admin("GET", "/users")
    assert "password" not in response.text
    assert "argon2" not in response.text
    assert "guid" in response.json()[0]


def test_a_list_is_paged_sorted_and_searched(viewer: Api) -> None:
    def ids(query: str) -> list[int]:
        return [row["id"] for row in viewer("GET", f"/loans?{query}").json()]

    response = viewer("GET", "/loans?limit=3&offset=1")
    assert [row["id"] for row in response.json()] == [33, 32, 31]        # the newest first
    assert response.headers["X-Total-Count"] == "34"
    assert ids("sort=lent&limit=2") == [1, 2]
    assert ids("sort=-id&limit=2") == [34, 33]
    assert ids("sort=returned&limit=1000")[-1] in range(28, 35)          # no value, so last
    assert ids("q=alma+winter&limit=1000") == ids("q=WINTER+alma&limit=1000") != []
    titles = [book["title"] for book in viewer("GET", "/books?sort=author_id").json()]
    assert titles[:2] == ["Harbour of Small Lights", "What the Tide Keeps"]     # by the author's name
    assert viewer("GET", "/books?q=%25").json() == []                    # a sign, not a pattern
    assert messages(viewer("GET", "/books?sort=created_at")) == {"sort": "There is no field created_at to sort by"}


def test_a_records_own_lists(viewer: Api) -> None:
    assert [book["id"] for book in viewer("GET", "/authors/1/books").json()] == [2, 1]
    assert viewer("GET", "/authors/99/books").status_code == 404


@pytest.mark.parametrize("id", ["99", "0", "-1", "99999999999999999999"])
def test_a_record_that_is_not_there(viewer: Api, id: str) -> None:
    response = viewer("GET", f"/books/{id}")
    assert (response.status_code, response.json()) == (404, {"detail": f"There is no book {id}"})


# ----- Changing


def test_adding_changing_and_deleting(manager: Api, db: Session) -> None:
    added = manager("POST", "/books", BOOK)
    assert added.status_code == 201
    id = added.json()["id"]
    assert added.json().items() >= BOOK.items()
    assert manager("GET", f"/books/{id}").json() == added.json()

    changed = manager("PUT", f"/books/{id}", {"title": "  Renamed ", "author_id": 3}).json()
    assert changed["title"] == "Renamed"
    assert changed["genre"] is changed["acquired"] is changed["replacement_cost"] is None        # left out, so gone

    book = db.get_one(Book, id)
    me = db.scalar(select(ApplicationUser.id).where(ApplicationUser.username == "manager"))
    assert (book.created_by_id, book.updated_by_id) == (me, me)

    assert manager("DELETE", f"/books/{id}").status_code == 204
    assert manager("GET", f"/books/{id}").status_code == 404
    entries = db.execute(select(AuditLog.username, AuditLog.action, AuditLog.description)
                         .where(AuditLog.reference_type == "book").order_by(AuditLog.id)).all()
    assert [tuple(entry) for entry in entries] == [
        ("manager", "create", ""),
        ("manager", "update", "acquired, author_id, genre, published, replacement_cost, title"),
        ("manager", "delete", "Renamed")]


def test_saving_without_a_change_is_not_audited(editor: Api, db: Session) -> None:
    book = editor("GET", "/books/1").json()
    body = {name: value for name, value in book.items() if name not in ("id", "cover_url", "updated_at")}
    assert editor("PUT", "/books/1", body).json() == book
    assert db.scalars(select(AuditLog).where(AuditLog.reference_type == "book")).all() == []


def test_each_problem_is_said_beside_its_field(editor: Api) -> None:
    wrong = {"title": " ", "author_id": None, "genre": "poetry", "published": 1200, "replacement_cost": "lots",
             "acquired": "2026-02-30", "in_print": None, "summary": "a\0b", "shelf": 3}
    assert messages(editor("POST", "/books", wrong)) == {
        "title": "A value is needed", "author_id": "A value is needed",
        "genre": "Choose one of fiction, history, science, travel", "published": "Must be at least 1400",
        "replacement_cost": "Enter an amount, such as 12.50", "acquired": "Enter a date, as YYYY-MM-DD",
        "in_print": "A value is needed", "summary": "Remove the null character", "shelf": "There is no such field"}
    also = {**BOOK, "title": "x" * 201, "published": 1999.5, "replacement_cost": 123456789.0}
    assert messages(editor("POST", "/books", also)) == {
        "title": "Use at most 200 characters", "published": "Enter a whole number",
        "replacement_cost": "That is too large"}
    assert messages(editor("POST", "/authors", {})) == {"name": "A value is needed"}


def test_what_the_database_refuses_is_said_beside_its_field_too(editor: Api) -> None:
    taken = editor("POST", "/authors", {"name": "tomasz wierzba"})
    assert messages(taken) == {"name": "Another author has this already"}
    assert messages(editor("POST", "/books", BOOK | {"author_id": 99})) == {"author_id": "There is no author 99"}
    loan = {"book_id": 1, "borrower": "Alma Reyes", "lent": "2026-12-10", "due": "2026-12-01"}
    assert messages(editor("POST", "/loans", loan)) == {"due": "Must not be before the day it was lent"}


def test_a_record_in_use_is_kept(manager: Api) -> None:
    response = manager("DELETE", "/authors/1")
    assert (response.status_code, response.json()) == (409, {"detail": "The author has 2 books"})
    assert manager("GET", "/authors/1").status_code == 200


# ----- Who may


def test_every_route_needs_a_session(client: TestClient) -> None:
    """Taken from the API's own description, so a route added later is covered."""
    open_to_all = {"/api/v1/auth/authenticate", "/api/v1/auth/refresh-token", "/api/v1/auth/logout",
                   "/api/v1/auth/passkey/options", "/api/v1/auth/passkey/authenticate", "/health",
                   "/api/v1/auth/password-reset", "/api/v1/auth/password-reset/check",
                   "/api/v1/auth/password-reset/complete"}
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if path not in open_to_all:
                response = client.request(method, path.replace("{id}", "1"), json={})
                assert response.status_code == 401, (method, path)
                checked += 1
    assert checked > 25


@pytest.mark.parametrize("spec", ALL, ids=lambda spec: spec.route)
def test_each_role_may_do_what_the_spec_says(client: TestClient, spec) -> None:
    ranks = ["viewer", "editor", "manager", "admin"]
    for rank, role in enumerate(ranks):
        user = sign_in(client, role)
        for method, path, needed in (
                ("GET", f"/{spec.route}", spec.access.read), ("GET", f"/{spec.route}/99", spec.access.read),
                ("POST", f"/{spec.route}", spec.access.write), ("PUT", f"/{spec.route}/99", spec.access.write),
                ("DELETE", f"/{spec.route}/99", spec.access.delete)):
            body = {"books": BOOK, "authors": {"name": role}, "users": USER | {"username": f"new-{role}"}, "loans": {
                "book_id": 1, "borrower": "A", "lent": "2026-01-01", "due": "2026-01-02"}}[spec.route]
            response = user(method, path, body if method in ("POST", "PUT") else None)
            assert (response.status_code == 403) == (rank < ranks.index(needed)), (role, method, path)


def test_a_change_of_role_counts_at_once(editor: Api, db: Session) -> None:
    db.execute(update(ApplicationUser).where(ApplicationUser.username == "editor").values(role="viewer"))
    db.commit()
    response = editor("POST", "/books", BOOK)
    assert (response.status_code, response.json()) == (403, {"detail": "This needs the editor role"})


# ----- Users


def test_a_user_is_added_with_a_password_and_can_sign_in(client: TestClient, admin: Api) -> None:
    for change, problem in (({"password": ""}, {"password": "A value is needed"}),
                            ({"password": "short"}, {"password": "Use at least 12 characters"}),
                            ({"username": "ADMIN"}, {"username": "Another user has this already"})):
        assert messages(admin("POST", "/users", USER | change)) == problem
    assert admin("POST", "/users", USER).status_code == 201
    sign_in(client, "newcomer")


def test_a_new_password_from_an_administrator_ends_the_users_sessions(
        client: TestClient, admin: Api, viewer: Api) -> None:
    body = {"username": "viewer", "role": "viewer", "is_active": True}
    assert admin("PUT", "/users/4", body).status_code == 200
    assert viewer("GET", "/auth/me").status_code == 200
    assert admin("PUT", "/users/4", body | {"password": "set by the administrator"}).status_code == 200
    assert viewer("GET", "/auth/me").status_code == 401
    assert authenticate(client, "viewer").status_code == 401


def test_there_is_always_an_administrator(admin: Api) -> None:
    me = {"username": "admin", "role": "admin", "is_active": True}
    refusal = (409, {"detail": "There must be at least one active administrator"})
    for change in ({"role": "manager"}, {"is_active": False}):
        response = admin("PUT", "/users/1", me | change)
        assert (response.status_code, response.json()) == refusal
    assert admin("DELETE", "/users/1").json() == {"detail": "You cannot delete your own account"}
    assert admin("PUT", "/users/2", {"username": "manager", "role": "admin", "is_active": True}).status_code == 200
    assert admin("PUT", "/users/1", me | {"role": "manager"}).status_code == 200
    assert admin("GET", "/users").status_code == 403


def test_deleting_a_user_keeps_what_they_did(client: TestClient, admin: Api, db: Session) -> None:
    added = sign_in(client, "editor")("POST", "/authors", {"name": "Someone New"}).json()
    assert admin("DELETE", "/users/3").status_code == 204
    assert admin("GET", f"/authors/{added['id']}").status_code == 200
    assert db.scalar(select(AuditLog.username).where(AuditLog.reference_type == "author")) == "editor"
