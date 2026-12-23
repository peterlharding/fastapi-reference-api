"""A forgotten password: a link by email, which sets a new one."""

import logging
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.tokens import now
from app.core.config import get_settings
from app.models import ApplicationUser, AuditLog, LoginAttempt, PasswordReset
from tests.helpers import PASSWORD, Api, authenticate, messages, sent_mail, sign_in

NEW_PASSWORD = "a new password, long enough"
ASK = "/api/v1/auth/password-reset"


@pytest.fixture(autouse=True)
def empty_outbox() -> None:
    sent_mail()


def ask(client: TestClient, email: str = "editor@example.com"):
    return client.post(ASK, json={"email": email})


def link_token(client: TestClient, email: str = "editor@example.com") -> str:
    assert ask(client, email).status_code == 202
    [message] = sent_mail()
    return re.findall(r"#token=(\S+)", message.get_content())[0]


def check(client: TestClient, token: str):
    return client.post(f"{ASK}/check", json={"token": token})


def complete(client: TestClient, token: str, password: str = NEW_PASSWORD):
    return client.post(f"{ASK}/complete", json={"token": token, "new_password": password})


def test_a_link_by_email_sets_a_new_password_and_ends_every_session(client: TestClient, db: Session) -> None:
    session = sign_in(client, "editor")
    assert ask(client, " Editor@Example.COM ").status_code == 202
    [message] = sent_mail()
    assert message["To"] == "editor@example.com"
    assert message["From"] == "Tests <tests@example.com>"
    body = message.get_content()
    assert "for editor on" in body
    assert "within 30 minutes" in body
    token = re.findall(r"https://app\.example\.com/reset-password#token=(\S+)", body)[0]

    assert check(client, token).json() == {"username": "editor"}
    assert complete(client, token).status_code == 204
    assert session("GET", "/auth/me").status_code == 401
    assert client.post("/api/v1/auth/refresh-token", json={"refresh_token": session.session["refresh_token"]}
                       ).status_code == 401
    assert authenticate(client, "editor").status_code == 401
    sign_in(client, "editor", NEW_PASSWORD)
    actions = db.scalars(select(AuditLog.action).where(AuditLog.username == "editor")).all()
    assert {"ask for a password reset", "reset password"} <= set(actions)


def test_the_answer_is_the_same_whoever_is_asked_for(client: TestClient, db: Session) -> None:
    db.execute(update(ApplicationUser).where(ApplicationUser.username == "viewer").values(is_active=False))
    db.commit()
    answers = [ask(client, email) for email in ("editor@example.com", "nobody@example.com", "viewer@example.com")]
    assert {(answer.status_code, answer.text) for answer in answers} == {(202, "null")}
    assert [message["To"] for message in sent_mail()] == ["editor@example.com"]


def test_a_link_works_once_and_not_for_long(client: TestClient, db: Session) -> None:
    token = link_token(client)
    assert complete(client, token).status_code == 204
    used = complete(client, token, "yet another new password")
    assert (used.status_code, used.json()) == (400, {"detail": "This link has expired or been used. Ask for a new one"})

    token = link_token(client)
    db.execute(update(PasswordReset).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert check(client, token).status_code == 400


def test_a_newer_link_or_a_new_password_ends_an_older_link(client: TestClient, editor: Api) -> None:
    older = link_token(client)
    newer = link_token(client)
    assert check(client, older).status_code == 400
    assert check(client, newer).status_code == 200
    changed = editor("POST", "/auth/change-password", {"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert changed.status_code == 200
    assert check(client, newer).status_code == 400


def test_an_account_made_inactive_cannot_use_its_link(client: TestClient, db: Session) -> None:
    token = link_token(client)
    db.execute(update(ApplicationUser).where(ApplicationUser.username == "editor").values(is_active=False))
    db.commit()
    assert complete(client, token).status_code == 400


def test_the_new_password_must_be_long_enough_and_the_link_still_works(client: TestClient) -> None:
    token = link_token(client)
    assert messages(complete(client, token, "short")) == {"new_password": "Use at least 12 characters"}
    assert complete(client, token).status_code == 204


def test_a_new_password_forgives_the_usernames_failed_sign_ins(client: TestClient, db: Session) -> None:
    for _ in range(4):
        authenticate(client, "editor", "a wrong guess")
    assert authenticate(client, "editor").status_code == 429
    assert complete(client, link_token(client)).status_code == 204
    # Those of the address stay: it may have been someone else's.
    scopes = db.scalars(select(LoginAttempt.scope).where(LoginAttempt.locked_until.is_not(None))).all()
    assert sorted(scopes) == ["ip"]


def test_asking_is_slowed_down_by_address_and_by_email(client: TestClient) -> None:
    for _ in range(4):      # the free attempts, and the one that locks
        assert ask(client, "nobody@example.com").status_code == 202
    assert ask(client, "nobody@example.com").status_code == 429
    assert ask(client, "editor@example.com").status_code == 429     # from the same address
    assert sent_mail() == []


def test_guessing_links_is_slowed_down(client: TestClient) -> None:
    for _ in range(4):
        assert check(client, "a guess").status_code == 400
    assert check(client, "a guess").status_code == 429
    assert complete(client, "a guess").status_code == 429


def test_what_is_sent_must_be_an_email_address(client: TestClient) -> None:
    assert set(messages(client.post(ASK, json={"email": "editor"}))) == {"email"}
    assert client.post(ASK, json={"email": "editor"}).status_code == 422
    assert client.post(ASK, json={"email": "a@b.c", "username": "x"}).status_code == 422


def test_without_email_only_an_administrator_can_help(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "mail_dir", "")
    answer = ask(client)
    assert (answer.status_code, answer.json()) == (
        503, {"detail": "This app cannot send email. Ask an administrator to set a new password"})


def test_the_link_is_never_logged(client: TestClient, caplog: pytest.LogCaptureFixture,
                                  capfd: pytest.CaptureFixture[str]) -> None:
    caplog.set_level(logging.DEBUG)
    token = link_token(client)
    complete(client, token, "short")
    complete(client, token)
    assert token not in caplog.text + "".join(capfd.readouterr())


def test_the_email_is_plain_text_with_the_link_whole(client: TestClient) -> None:
    ask(client)
    [message] = sent_mail()
    raw = bytes(message)
    assert message["Content-Transfer-Encoding"] == "7bit"
    assert re.search(rb"\nhttps://app\.example\.com/reset-password#token=[\w-]{43}\n", raw)
    assert message["Message-ID"].endswith("@example.com>")
