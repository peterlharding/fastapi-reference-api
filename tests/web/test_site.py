"""The website, as a browser uses it."""

import re
from datetime import timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth.tokens import now
from app.identity import APP_SLUG
from app.models import ApplicationUser, Author, Book, WebSession
from app.records.specs import ALL
from app.web.render import HERE, PAGE_HEADERS
from app.web.session import safe_next
from tests.authenticator import Authenticator
from tests.helpers import ORIGIN, PASSWORD, sent_mail, sign_in

FORM = {"Sec-Fetch-Site": "same-origin", "Origin": ORIGIN}
NEW_PASSWORD = "a new password, long enough"
BOOK = {"title": "A New Book", "author_id": "2", "genre": "travel", "published": "2020", "replacement_cost": "12.50",
        "acquired": "2026-01-02", "in_print": "on", "summary": ""}


class Browser:

    def __init__(self, client: TestClient):
        self.client = client

    def get(self, path: str) -> Response:
        return self.client.get(path)

    def post(self, path: str, data: dict[str, str] | None = None) -> Response:
        return self.client.post(path, data=data, headers=FORM)

    def send(self, path: str, body: object = None) -> Response:
        return self.client.post(path, json=body or {}, headers=FORM)

    def sign_in(self, username: str, password: str = PASSWORD, next: str = "/") -> Response:
        return self.post("/sign-in", {"username": username, "password": password, "next": next})


@pytest.fixture
def browser(client: TestClient) -> Browser:
    return Browser(client)


def signed_in(browser: Browser, username: str) -> Browser:
    assert browser.sign_in(username).status_code == 303
    return browser


def text_of(response: Response) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", response.text)))


# ----- Signing in and out


def test_a_page_asks_for_a_sign_in_and_then_opens(browser: Browser) -> None:
    asked = browser.get("/books?q=salt")
    assert (asked.status_code, asked.headers["Location"]) == (303, "/sign-in?next=%2Fbooks%3Fq%3Dsalt")
    assert 'name="next" value="/books?q=salt"' in browser.get(asked.headers["Location"]).text
    answer = browser.sign_in("editor", next="/books?q=salt")
    assert (answer.status_code, answer.headers["Location"]) == (303, "/books?q=salt")
    cookie = answer.headers["Set-Cookie"]
    assert cookie.startswith(f"__Host-{APP_SLUG}_session=")
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert attribute in cookie
    assert "The Salt Road North" in browser.get("/books?q=salt").text
    assert browser.get("/sign-in").status_code == 303


def test_a_refusal_keeps_the_username_and_not_the_password(browser: Browser) -> None:
    refused = browser.sign_in("editor", "a secret guess")
    assert refused.status_code == 401
    assert "Invalid username or password." in refused.text
    assert 'value="editor"' in refused.text
    assert "a secret guess" not in refused.text
    for _ in range(3):
        browser.sign_in("editor", "a secret guess")
    locked = browser.sign_in("editor")
    assert locked.status_code == 429
    assert "Too many attempts. Try again in 60 seconds." in locked.text


@pytest.mark.parametrize("path", ["https://evil.test", "//evil.test", "/\\evil.test", "/\t/evil.test", "evil", ""])
def test_signing_in_never_goes_on_to_another_site(path: str) -> None:
    assert safe_next(path) == "/"


def test_signing_out_ends_the_session(browser: Browser, db: Session) -> None:
    signed_in(browser, "editor")
    cookies = dict(browser.client.cookies)
    assert browser.post("/sign-out").headers["Location"] == "/sign-in"
    assert db.scalar(select(func.count()).select_from(WebSession)) == 0
    browser.client.cookies.update(cookies)
    assert browser.get("/").status_code == 303


@pytest.mark.parametrize("change", ["expired", "inactive", "everywhere"])
def test_what_else_ends_a_session(browser: Browser, db: Session, change: str) -> None:
    signed_in(browser, "editor")
    assert browser.get("/").status_code == 200
    if change == "expired":
        db.execute(update(WebSession).values(expires_at=now() - timedelta(seconds=1)))
    elif change == "inactive":
        db.execute(update(ApplicationUser).values(is_active=False))
    else:
        sign_in(browser.client, "editor")("POST", "/auth/revoke-all")       # from the API
    db.commit()
    assert browser.get("/").status_code == 303


@pytest.mark.parametrize("headers", [
    {}, {"Sec-Fetch-Site": "cross-site", "Origin": ORIGIN}, {"Sec-Fetch-Site": "same-site"},
    {"Origin": "https://evil.test"}, {"Origin": "null"}])
def test_another_sites_form_is_refused(browser: Browser, db: Session, headers: dict[str, str]) -> None:
    signed_in(browser, "admin")
    for path in ("/authors/new", "/loans/1/delete", "/sign-out", "/sign-in", "/account/sign-out-everywhere"):
        assert browser.client.post(path, data={"name": "Forged"}, headers=headers).status_code == 403
    assert db.scalar(select(Author).where(Author.name == "Forged")) is None


def test_an_older_browsers_form_is_known_by_its_origin(browser: Browser) -> None:
    body = {"username": "editor", "password": PASSWORD}
    assert browser.client.post("/sign-in", data=body, headers={"Origin": ORIGIN}).status_code == 303


# ----- Pages


def test_every_page_opens_under_the_strict_headers(browser: Browser) -> None:
    signed_in(browser, "admin")
    paths = ["/", "/account"]
    for spec in ALL:
        base = f"/{spec.route}"
        paths += [base, f"{base}/new", f"{base}/1", f"{base}/1/edit", f"{base}/1/delete", f"{base}?q=nothing+like+it"]
    for path in [*paths, "/nothing", "/books/99"]:
        page = browser.get(path)
        assert page.status_code == (404 if path in ("/nothing", "/books/99") else 200), path
        assert page.headers.items() >= {k.lower(): v for k, v in PAGE_HEADERS.items()}.items(), path
        # Nothing inline, which the policy would refuse.
        assert not re.search(r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)", page.text), path


def test_the_static_files_are_there(browser: Browser) -> None:
    for path in set(re.findall(r'(?:href|src)="(/static/[^"]+)"', browser.get("/sign-in").text)):
        assert browser.get(path).status_code == 200, path
    # A comment naming a source map would have the browser look for a file that is not there.
    for file in (HERE / "static" / "vendor").iterdir():
        assert "sourceMappingURL" not in file.read_text()


def test_each_role_sees_what_it_may_do(browser: Browser) -> None:
    signed_in(browser, "viewer")
    home, books, book = browser.get("/").text, browser.get("/books").text, browser.get("/books/1").text
    assert 'href="/users"' not in home
    assert "/books/new" not in books
    assert "/edit" not in books + book
    assert "/delete" not in book
    for path in ("/users", "/books/new", "/books/1/edit", "/books/1/delete"):
        assert browser.get(path).status_code == 403
    assert browser.post("/books/new", BOOK).status_code == 403
    assert browser.post("/loans/1/delete").status_code == 403

    signed_in(browser, "editor")
    assert "/books/1/edit" in browser.get("/books/1").text
    assert "/books/1/delete" not in browser.get("/books/1").text


def test_a_list_is_searched_sorted_and_paged_by_its_address(browser: Browser) -> None:
    signed_in(browser, "viewer")
    first = browser.get("/loans")
    assert "1-25 of 34" in first.text
    assert 'href="/loans?page=2"' in first.text
    second = browser.get("/loans?page=2")
    assert "26-34 of 34" in second.text
    assert browser.get("/loans?page=9").headers["Location"] == "/loans?q=&sort=-lent&page=2"
    found = browser.get("/loans?q=alma&sort=borrower")
    assert 'aria-sort="ascending"' in found.text
    assert "sort=-borrower" in found.text
    assert "q=alma" in found.text
    assert "Boris" not in found.text
    assert 'No books match "<b>"' in unescape(browser.get("/books?q=%3Cb%3E").text)
    assert "<b>" not in browser.get("/books?q=%3Cb%3E").text


def test_a_record_shows_names_for_ids_and_its_own_lists(browser: Browser) -> None:
    signed_in(browser, "viewer")
    assert '<a href="/authors/1">Marguerite Ashdown</a>' in browser.get("/books/1").text
    author = text_of(browser.get("/authors/1"))
    assert "The Salt Road North" in author
    assert "Total 77.50" in author


# ----- Forms


def test_adding_editing_and_deleting(browser: Browser, db: Session) -> None:
    signed_in(browser, "manager")
    added = browser.post("/books/new", BOOK)
    assert added.status_code == 303
    where = added.headers["Location"].removesuffix("?done=added")
    book = db.scalars(select(Book).where(Book.title == "A New Book")).one()
    assert where == f"/books/{book.id}"
    assert (str(book.replacement_cost), book.in_print, book.summary) == ("12.50", True, None)
    assert "Added" in browser.get(added.headers["Location"]).text

    form = browser.get(f"{where}/edit").text
    assert '<option value="2" selected>Tomasz Wierzba</option>' in form
    assert 'value="12.50"' in form
    saved = browser.post(f"{where}/edit", {name: value for name, value in BOOK.items() if name != "in_print"})
    assert saved.headers["Location"] == f"{where}?done=saved"
    db.refresh(book)
    assert book.in_print is False

    assert "cannot be undone" in browser.get(f"{where}/delete").text
    assert browser.post(f"{where}/delete").headers["Location"] == "/books?done=deleted"
    assert browser.get(where).status_code == 404


def test_a_form_comes_back_with_what_was_typed_and_every_problem(browser: Browser) -> None:
    signed_in(browser, "editor")
    page = browser.post("/books/new", {**BOOK, "title": "", "published": "soon", "author_id": "3"})
    assert page.status_code == 422
    assert "A value is needed" in page.text
    assert "Enter a whole number" in page.text
    assert 'value="soon"' in page.text
    assert '<option value="3" selected>' in page.text
    taken = browser.post("/authors/2/edit", {"name": "Ines Carvalhal"})
    assert "Another author has this already" in taken.text
    assert "Edit Tomasz Wierzba" in taken.text
    assert 'value="Ines Carvalhal"' in taken.text


def test_what_people_type_is_never_taken_for_html(browser: Browser) -> None:
    signed_in(browser, "editor")
    nasty = '"><script>alert(1)</script>'
    where = browser.post("/authors/new", {"name": nasty, "notes": nasty}).headers["Location"]
    for path in (where, "/authors", "/books/new"):
        assert "<script>alert" not in browser.get(path).text
        assert "&lt;script&gt;" in browser.get(path).text


def test_a_record_in_use_says_why_it_stays(browser: Browser) -> None:
    signed_in(browser, "manager")
    kept = browser.post("/authors/1/delete")
    assert kept.status_code == 409
    assert "Not deleted: The author has 2 books." in kept.text


def test_the_last_administrator_is_refused_in_the_form(browser: Browser) -> None:
    signed_in(browser, "admin")
    refused = browser.post("/users/1/edit", {"username": "admin", "role": "viewer", "is_active": "on",
                                             "password": "a new one that is long"})
    assert refused.status_code == 409
    assert "There must be at least one active administrator" in refused.text
    assert "a new one that is long" not in refused.text
    assert browser.sign_in("admin").status_code == 303      # the password was not changed either


# ----- The account


def test_changing_the_password_keeps_only_this_session(browser: Browser) -> None:
    signed_in(browser, "editor")
    other = dict(browser.client.cookies)
    signed_in(browser, "editor")
    new = "another password entirely"
    wrong = browser.post("/account/password", {"current_password": "a guess", "new_password": new})
    assert wrong.status_code == 403
    assert "That is not your current password" in wrong.text
    short = browser.post("/account/password", {"current_password": PASSWORD, "new_password": "short"})
    assert "Use at least 12 characters" in short.text
    done = browser.post("/account/password", {"current_password": PASSWORD, "new_password": new})
    assert "Password changed" in browser.get(done.headers["Location"]).text
    browser.client.cookies.clear()
    browser.client.cookies.update(other)
    assert browser.get("/account").status_code == 303
    browser.client.cookies.clear()
    assert browser.sign_in("editor", new).status_code == 303


def test_signing_out_everywhere(browser: Browser) -> None:
    signed_in(browser, "editor")
    assert browser.post("/account/sign-out-everywhere").headers["Location"] == "/sign-in"
    assert browser.get("/account").status_code == 303


def test_a_passkey_signs_in_to_the_website(browser: Browser) -> None:
    signed_in(browser, "editor")
    device = Authenticator()
    refused = browser.send("/account/passkeys/options", {"current_password": "a guess"})
    assert (refused.status_code, refused.json()) == (403, {"detail": "That is not your current password."})
    made = browser.send("/account/passkeys/options", {"current_password": PASSWORD}).json()
    added = browser.send("/account/passkeys", {"challenge_id": made["challenge_id"], "name": "Laptop",
                                               "credential": device.create(made["options"])})
    assert "Laptop" in browser.get(added.json()["next"]).text

    browser.post("/sign-out")
    asked = browser.send("/sign-in/passkey/options").json()
    body = {"challenge_id": asked["challenge_id"], "credential": device.get(asked["options"])}
    assert browser.send("/sign-in/passkey?next=/books", body).json() == {"next": "/books"}
    assert browser.get("/books").status_code == 200
    assert browser.send("/sign-in/passkey", body).json() == {"detail": "The passkey was not accepted."}

    remove = re.search(r'action="(/account/passkeys/[^"]+/delete)"', browser.get("/account").text)
    assert remove
    browser.post(remove[1])
    assert "Laptop" not in browser.get("/account").text


# ----- A forgotten password


def test_a_forgotten_password_is_set_again_from_the_emailed_link(browser: Browser) -> None:
    sent_mail()
    page = browser.get("/sign-in")
    assert 'href="/forgot-password"' in page.text
    asked = browser.post("/forgot-password", {"email": "editor@example.com"})
    assert asked.status_code == 200
    assert "If editor@example.com is the address of an account here" in text_of(asked)
    [message] = sent_mail()
    token = re.findall(r"#token=(\S+)", message.get_content())[0]

    form = browser.get("/reset-password")
    assert form.headers["Content-Security-Policy"] == PAGE_HEADERS["Content-Security-Policy"]
    assert 'src="/static/reset-password.js' in form.text
    unlike = browser.post("/reset-password", {"token": token, "new_password": NEW_PASSWORD, "again": "different"})
    assert unlike.status_code == 422
    assert "The two passwords are not the same" in unlike.text
    assert f'value="{token}"' in unlike.text            # the address no longer has it
    assert NEW_PASSWORD not in unlike.text
    done = browser.post("/reset-password", {"token": token, "new_password": NEW_PASSWORD, "again": NEW_PASSWORD})
    assert (done.status_code, done.headers["Location"]) == (303, "/sign-in?done=reset")
    assert browser.get(done.headers["Location"]).text.count("Your new password is set. Sign in with it.") == 1
    assert browser.sign_in("editor", NEW_PASSWORD).status_code == 303

    again = browser.post("/reset-password", {"token": token, "new_password": NEW_PASSWORD, "again": NEW_PASSWORD})
    assert again.status_code == 400
    assert "This link has expired or been used. Ask for a new one." in text_of(again)
    assert 'href="/forgot-password"' in again.text


def test_the_forgotten_password_form_checks_the_address(browser: Browser) -> None:
    refused = browser.post("/forgot-password", {"email": "editor"})
    assert refused.status_code == 422
    assert "Enter your email address" in refused.text


def test_without_email_there_is_no_link_to_follow(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "mail_dir", "")
    assert "forgot-password" not in browser.get("/sign-in").text
    refused = browser.post("/forgot-password", {"email": "editor@example.com"})
    assert refused.status_code == 503
    assert "This app cannot send email. Ask an administrator to set a new password." in text_of(refused)


def test_the_new_password_pages_need_no_session(client: TestClient) -> None:
    for path in ("/forgot-password", "/reset-password"):
        page = client.get(path)
        assert page.status_code == 200
        assert page.headers["Cache-Control"] == "no-store"
