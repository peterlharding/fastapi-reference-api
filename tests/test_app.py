"""The app as a whole: headers, errors, settings and what must never be logged."""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import AuditLog, SpentToken
from prune import prune
from tests.helpers import PASSWORD, Api, authenticate, sign_in

GOOD: dict[str, Any] = {"release": "prod", "db_name": "app", "db_user": "app", "db_password": "x",
                        "jwt_secret": "s" * 32, "app_origins": "https://app.example.com",
                        "mail_dir": "", "mail_from": ""}


def test_health_and_versions(client: TestClient, viewer: Api) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    versions = viewer("GET", "/instance-metadata").json()
    assert versions["app_version"].count(".") == 2
    assert versions["db_version"] >= "0004"


def test_every_api_response_has_the_security_headers(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.auth import signin

    def fail(*_: Any) -> None:
        raise RuntimeError("a bug")

    refused = client.get("/api/v1/books")
    monkeypatch.setattr(signin, "check_password", fail)
    broken = authenticate(client, "editor")
    assert (broken.status_code, broken.json()) == (500, {"detail": "Something went wrong. Please try again"})
    for response in (refused, broken, client.get("/api/v1/nothing")):
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")
        assert "detail" in response.json()


def test_another_host_is_refused(client: TestClient) -> None:
    assert client.get("/health", headers={"Host": "evil.test"}).status_code == 400


def test_the_documentation_and_cors_are_off_unless_asked_for(client: TestClient) -> None:
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    response = client.get("/health", headers={"Origin": "https://evil.test"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_a_password_or_token_is_never_logged_or_sent_back(
        client: TestClient, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]) -> None:
    caplog.set_level(logging.DEBUG)
    session = sign_in(client, "editor").session
    wrong = authenticate(client, "editor", "a secret guess")
    misplaced = client.post("/api/v1/auth/authenticate", json={"username": "editor", "password": ["a secret guess"]})
    assert misplaced.status_code == 422
    output = caplog.text + "".join(capfd.readouterr()) + wrong.text + misplaced.text
    for secret in (PASSWORD, "a secret guess", session["token"], session["refresh_token"]):
        assert secret not in output


def test_settings_that_are_safe_are_accepted() -> None:
    settings = Settings(**GOOD, allowed_hosts="internal.example.com, 10.0.0.1")
    assert settings.passkey_rp_id == "app.example.com"
    assert settings.allowed_hosts == ["10.0.0.1", "app.example.com", "internal.example.com"]
    assert settings.password_reset_url == "https://app.example.com/reset-password"
    assert not settings.sends_mail
    relay: dict[str, Any] = {"smtp_host": "127.0.0.1", "smtp_security": "none", "mail_from": "a@example.com"}
    assert Settings(**GOOD | relay).sends_mail


@pytest.mark.parametrize(("change", "reason"), [
    ({"jwt_secret": "short"}, "at least 32 bytes"),
    ({"cookie_secure": False}, "COOKIE_SECURE"),
    ({"app_origins": "http://app.example.com"}, "must be https"),
    ({"app_origins": ""}, "at least one origin"),
    ({"app_origins": "https://app.example.com/"}, "is not an origin"),
    ({"cors_origins": "*"}, "is not an origin"),
    ({"mail_dir": "var/mail", "mail_from": "a@example.com"}, "MAIL_DIR is for development"),
    ({"smtp_host": "mail.example.com"}, "MAIL_FROM is needed"),
    ({"smtp_host": "mail.example.com", "mail_from": "a@example.com", "smtp_security": "none"},
     "a relay on this machine"),
    ({"password_reset_url": "https://elsewhere.example.com/reset"}, "PASSWORD_RESET_URL"),
])
def test_settings_that_are_not_stop_the_app(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValidationError, match=reason):
        Settings(**GOOD | change)


def test_pruning_deletes_only_what_is_useless(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    import uuid
    from datetime import timedelta

    from app.auth.tokens import now
    from app.core.config import get_settings

    sign_in(client, "editor")
    for days in (-1, 1):
        db.add(SpentToken(jti=uuid.uuid4(), reason="test", expires_at=now() + timedelta(days=days)))
        db.add(AuditLog(user_guid="x", username="x", action="x", reference_type="x",
                        created_at=now() - timedelta(days=30 + days)))
    db.flush()
    counts = prune(db, dry_run=True)
    assert counts["spent_token"] == 1
    assert "audit_log" not in counts
    monkeypatch.setattr(get_settings(), "audit_log_retention_days", 30)
    assert prune(db)["audit_log"] == 1
    assert set(prune(db).values()) == {0}
    assert authenticate(client, "editor").status_code == 200
