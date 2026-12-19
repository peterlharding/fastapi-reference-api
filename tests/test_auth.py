"""Sessions: signing in, renewing, signing out, and what ends them."""

from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.auth import COOKIE
from app.auth import passwords, tokens
from app.auth.refresh import digest
from app.auth.tokens import now
from app.core.config import get_settings
from app.identity import APP_SLUG
from app.models import ApplicationUser, AuditLog, LoginAttempt, RefreshToken
from tests.helpers import FROM_APP, PASSWORD, Api, authenticate, messages, sign_in

REFRESH = "/api/v1/auth/refresh-token"
NEW_PASSWORD = "another password entirely"


def get_user(db: Session, username: str) -> ApplicationUser:
    return db.scalars(select(ApplicationUser).where(ApplicationUser.username == username)).one()


def refresh(client: TestClient, token: str):
    return client.post(REFRESH, json={"refresh_token": token})


# ----- Signing in


def test_signing_in_gives_a_session_that_works(client: TestClient, db: Session) -> None:
    response = authenticate(client, "Editor ")      # the case and the spaces of a username do not matter
    assert response.status_code == 200
    session = response.json()
    assert session["refresh_interval"] == 900
    assert session["token_type"] == "bearer"
    user = get_user(db, "editor")
    assert session["user"] == {"guid": str(user.guid), "username": "editor", "email": "editor@example.com",
                               "first_name": "Edie", "last_name": "Editor", "roles": ["editor"]}
    assert Api(client, session)("GET", "/auth/me").json() == session["user"]
    assert user.last_login_date
    assert db.scalar(select(AuditLog.description).where(AuditLog.action == "sign in")) == "password"


def test_every_refusal_is_the_same(client: TestClient, db: Session) -> None:
    db.execute(update(ApplicationUser).where(ApplicationUser.username == "viewer").values(is_active=False))
    db.commit()
    refusals = [authenticate(client, "editor", "not the password"), authenticate(client, "nobody"),
                authenticate(client, "viewer")]
    assert {(r.status_code, r.text) for r in refusals} == {(401, '{"detail":"Invalid username or password"}')}
    assert all(r.headers["WWW-Authenticate"] == "Bearer" for r in refusals)


def test_a_password_hash_made_with_old_settings_is_made_again(client: TestClient, db: Session) -> None:
    from argon2 import PasswordHasher

    user = get_user(db, "editor")
    user.password_hash = old = PasswordHasher(time_cost=1, memory_cost=1024).hash(PASSWORD)
    db.commit()
    sign_in(client, "editor")
    db.refresh(user)
    assert user.password_hash != old
    assert not passwords.needs_rehash(user.password_hash or "")
    sign_in(client, "editor")


def test_a_password_from_before_the_length_rule_still_signs_in(client: TestClient, db: Session) -> None:
    from argon2 import PasswordHasher

    user = get_user(db, "editor")
    user.password_hash = PasswordHasher(time_cost=1, memory_cost=1024).hash("short")
    db.commit()
    sign_in(client, "editor", "short")
    db.refresh(user)
    assert not passwords.needs_rehash(user.password_hash or "")


# ----- Throttling


def test_guesses_are_slowed_down_even_when_one_is_right(client: TestClient) -> None:
    for _ in range(4):      # three are free, and the fourth locks
        assert authenticate(client, "editor", "a guess").status_code == 401
    response = authenticate(client, "editor")
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many attempts"}
    assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_each_further_failure_doubles_the_wait_up_to_a_limit(client: TestClient, db: Session) -> None:
    waits = []
    for _ in range(9):
        authenticate(client, "editor", "a guess")
        attempt = db.scalars(select(LoginAttempt).where(LoginAttempt.scope == "user")).one()
        db.refresh(attempt)
        waits.append(round((attempt.locked_until - attempt.last_failure_at).total_seconds())
                     if attempt.locked_until else 0)
        db.execute(update(LoginAttempt).values(locked_until=None))      # as if it had passed
        db.commit()
    assert waits == [0, 0, 0, 60, 120, 240, 480, 900, 900]


def test_an_address_is_locked_for_every_username(client: TestClient) -> None:
    for name in ("a", "b", "c", "d"):
        authenticate(client, name)
    assert authenticate(client, "editor").status_code == 429


def test_a_username_is_locked_from_every_address(client: TestClient, db: Session) -> None:
    for _ in range(4):
        authenticate(client, "editor", "a guess")
    db.execute(update(LoginAttempt).where(LoginAttempt.scope == "ip").values(subject="192.0.2.1"))
    db.commit()
    assert authenticate(client, "editor").status_code == 429
    assert authenticate(client, "viewer").status_code == 200


def test_signing_in_or_a_quiet_spell_forgives_failures(client: TestClient, db: Session) -> None:
    for _ in range(2):
        authenticate(client, "editor", "a guess")
    sign_in(client, "editor")
    assert db.scalar(select(func.count()).select_from(LoginAttempt)) == 0
    for _ in range(4):
        authenticate(client, "editor", "a guess")
    db.execute(update(LoginAttempt).values(last_failure_at=now() - timedelta(hours=1), locked_until=None))
    db.commit()
    authenticate(client, "editor", "a guess")
    assert set(db.scalars(select(LoginAttempt.failure_count))) == {1}


# ----- Refresh tokens


def test_a_refresh_token_works_once_and_gives_its_replacement(client: TestClient, db: Session) -> None:
    first = sign_in(client, "editor").session
    second = refresh(client, first["refresh_token"]).json()
    assert second["refresh_token"] != first["refresh_token"]
    assert Api(client, second)("GET", "/auth/me").status_code == 200
    assert refresh(client, second["refresh_token"]).status_code == 200
    assert db.scalar(select(func.count(RefreshToken.family.distinct()))) == 1


def age_first_use(db: Session, token: str, seconds: int) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.token_hash == digest(token))
               .values(used_at=now() - timedelta(seconds=seconds)))
    db.commit()


def test_using_one_again_soon_is_a_retry(client: TestClient, db: Session) -> None:
    token = sign_in(client, "editor").session["refresh_token"]
    refresh(client, token)
    age_first_use(db, token, 50)
    assert refresh(client, token).status_code == 200


def test_using_one_again_later_ends_its_family_and_no_other(client: TestClient, db: Session) -> None:
    other = sign_in(client, "editor").session["refresh_token"]
    stolen = sign_in(client, "editor").session["refresh_token"]
    replacement = refresh(client, stolen).json()["refresh_token"]
    age_first_use(db, stolen, 70)
    assert refresh(client, stolen).json() == {"detail": "Refresh token was already used; sign in again"}
    assert refresh(client, replacement).json() == {"detail": "Refresh token has been revoked"}
    assert refresh(client, other).status_code == 200


def test_an_expired_or_unknown_one_is_refused(client: TestClient, db: Session) -> None:
    token = sign_in(client, "editor").session["refresh_token"]
    db.execute(update(RefreshToken).values(expires_at=now()))
    db.commit()
    assert refresh(client, token).status_code == 401
    assert refresh(client, "made up").json() == {"detail": "Invalid refresh token"}


def test_refreshing_is_throttled_by_address(client: TestClient) -> None:
    token = sign_in(client, "editor").session["refresh_token"]
    for _ in range(4):
        assert refresh(client, "a guess").status_code == 401
    assert refresh(client, token).status_code == 429


# ----- The cookie


def test_a_browser_gets_its_refresh_token_in_a_cookie(client: TestClient) -> None:
    response = authenticate(client, "editor", refresh_cookie=True)
    assert response.json()["refresh_token"] is None
    name, _, attributes = response.headers["Set-Cookie"].partition("=")
    assert name == f"__Secure-{APP_SLUG}_refresh_token"
    assert set(attributes.split("; ")[1:]) == {"HttpOnly", "Max-Age=7776000", "Path=/api/v1/auth", "SameSite=strict",
                                               "Secure"}
    renewed = client.post(REFRESH, headers=FROM_APP)
    assert renewed.status_code == 200
    assert renewed.json()["refresh_token"] is None
    assert renewed.headers["Set-Cookie"] != response.headers["Set-Cookie"]


@pytest.mark.parametrize("headers", [{}, {**FROM_APP, "Sec-Fetch-Site": "cross-site"},
                                     {**FROM_APP, "Sec-Fetch-Site": "same-site"}])
@pytest.mark.parametrize("path", ["authenticate", "refresh-token", "logout", "passkey/authenticate"])
def test_the_cookie_is_for_the_apps_own_scripts(client: TestClient, path: str, headers: dict[str, str]) -> None:
    body = {"authenticate": {"username": "editor", "password": PASSWORD, "refresh_cookie": True},
            "passkey/authenticate": {"challenge_id": "x", "credential": {}, "refresh_cookie": True}}.get(path)
    assert client.post(f"/api/v1/auth/{path}", json=body, headers=headers).status_code == 403


def test_a_refused_cookie_is_cleared_and_a_missing_one_is_no_guess(client: TestClient, db: Session) -> None:
    for _ in range(5):
        response = client.post(REFRESH, headers=FROM_APP)
        assert (response.status_code, response.json()) == (401, {"detail": "Not signed in"})
    client.cookies.set(COOKIE, "made up")
    response = client.post(REFRESH, headers=FROM_APP)
    assert response.status_code == 401
    assert f'{COOKIE}=""' in response.headers["Set-Cookie"]
    assert "Max-Age=0" in response.headers["Set-Cookie"]


# ----- Access tokens


def test_a_token_that_is_not_good_right_now_is_refused(client: TestClient, db: Session, editor: Api) -> None:
    secret = get_settings().jwt_secret.get_secret_value()
    good = jwt.decode(editor.session["token"], secret, ["HS256"], audience="access")

    def status(token: str) -> int:
        return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code

    assert status(jwt.encode(good, secret, "HS256")) == 200
    bad = {
        "expired": jwt.encode(good | {"exp": now() - timedelta(seconds=1)}, secret, "HS256"),
        "signed by another": jwt.encode(good, "x" * 40, "HS256"),
        "not signed": jwt.encode(good, None, "none"),  # ty: ignore[invalid-argument-type]
        "someone unknown": jwt.encode(good | {"sub": "11111111-1111-4111-8111-111111111111"}, secret, "HS256"),
        "a passkey challenge": tokens.sign("passkey", good["sub"], timedelta(minutes=5)),
        "no id": jwt.encode({k: v for k, v in good.items() if k != "jti"}, secret, "HS256"),
        "nonsense": "nonsense",
    }
    assert {why: status(token) for why, token in bad.items()} == dict.fromkeys(bad, 401)

    db.execute(update(ApplicationUser).where(ApplicationUser.username == "editor").values(is_active=False))
    db.commit()
    assert status(editor.session["token"]) == 401


# ----- Signing out, and a new password


def test_signing_out_ends_both_tokens_and_can_be_repeated(client: TestClient, editor: Api) -> None:
    body = {"refresh_token": editor.session["refresh_token"]}
    assert editor("POST", "/auth/logout", body).status_code == 204
    assert editor("GET", "/auth/me").status_code == 401
    assert refresh(client, body["refresh_token"]).status_code == 401
    assert editor("POST", "/auth/logout", body).status_code == 204


def test_signing_out_works_after_the_access_token_has_expired(client: TestClient) -> None:
    authenticate(client, "editor", refresh_cookie=True)
    response = client.post("/api/v1/auth/logout", headers=FROM_APP)
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["Set-Cookie"]
    assert client.post(REFRESH, headers=FROM_APP).status_code == 401


def test_nobody_can_sign_another_user_out(client: TestClient, editor: Api, viewer: Api) -> None:
    editor("POST", "/auth/logout", {"refresh_token": viewer.session["refresh_token"]})
    assert refresh(client, viewer.session["refresh_token"]).status_code == 200


def test_signing_out_everywhere_ends_every_session(client: TestClient, editor: Api, viewer: Api) -> None:
    other = sign_in(client, "editor")
    assert editor("POST", "/auth/revoke-all").status_code == 200
    for session in (editor, other):
        assert session("GET", "/auth/me").status_code == 401
        assert refresh(client, session.session["refresh_token"]).status_code == 401
    assert viewer("GET", "/auth/me").status_code == 200
    assert sign_in(client, "editor")("GET", "/auth/me").status_code == 200


def test_a_new_password_ends_the_other_sessions(client: TestClient, editor: Api) -> None:
    other = sign_in(client, "editor")
    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    changed = editor("POST", "/auth/change-password", body)
    assert changed.status_code == 200
    assert Api(client, changed.json())("GET", "/auth/me").status_code == 200
    assert other("GET", "/auth/me").status_code == 401
    assert refresh(client, other.session["refresh_token"]).status_code == 401
    assert authenticate(client, "editor").status_code == 401
    sign_in(client, "editor", NEW_PASSWORD)


def test_a_new_password_needs_the_current_one_and_enough_length(editor: Api) -> None:
    short = editor("POST", "/auth/change-password", {"current_password": PASSWORD, "new_password": "short"})
    assert messages(short) == {"new_password": "Use at least 12 characters"}
    body = {"current_password": "a guess", "new_password": NEW_PASSWORD}
    wrong = editor("POST", "/auth/change-password", body)
    assert (wrong.status_code, wrong.json()) == (403, {"detail": "That is not your current password"})
    for _ in range(3):
        editor("POST", "/auth/change-password", body)
    assert editor("POST", "/auth/change-password", body).status_code == 429
    assert editor("GET", "/auth/me").status_code == 200
