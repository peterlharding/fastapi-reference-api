"""/api/v1/auth: sessions and passkeys, as the React reference's API contract has them.

The refresh token goes to a browser in an HttpOnly cookie, and to a native app in the body.
"""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, Cookie, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy.orm import Session

from app.api.deps import Bearer, CurrentUser, read_session, require_same_origin
from app.auth import passkeys, refresh, reset, signin, throttle, tokens
from app.auth.passwords import MAX_LENGTH
from app.core import mail
from app.core.config import get_settings
from app.db.session import Db
from app.identity import APP_SLUG
from app.models import ApplicationUser, Passkey
from app.records.values import no_nul
from app.services.problems import NotSignedIn

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_PATH = "/api/v1/auth"

# With __Secure- a browser refuses to let a page without HTTPS, such as one an attacker serves, set the cookie.
COOKIE = f"{'__Secure-' if get_settings().cookie_secure else ''}{APP_SLUG}_refresh_token"

RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE, include_in_schema=False)]
Password = Annotated[SecretStr, Field(max_length=MAX_LENGTH)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignIn(_In):
    username: Annotated[str, StringConstraints(max_length=255), no_nul]
    password: Password
    refresh_cookie: bool = False


class RefreshIn(_In):
    refresh_token: str


class ChangePassword(_In):
    current_password: Password
    new_password: SecretStr


class ConfirmPassword(_In):
    current_password: Password


class ResetRequest(_In):
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$"), no_nul]


class ResetToken(_In):
    token: Annotated[str, StringConstraints(max_length=100)]


class Reset(ResetToken):
    new_password: SecretStr


class ResetFor(BaseModel):
    username: str


class PasskeySignIn(_In):
    challenge_id: str
    credential: dict[str, Any]
    refresh_cookie: bool = False


class NewPasskey(_In):
    challenge_id: str
    name: Annotated[
        str, StringConstraints(min_length=1, max_length=passkeys.NAME_LENGTH, strip_whitespace=True), no_nul]
    credential: dict[str, Any]


class UserOut(BaseModel):
    guid: uuid.UUID
    username: str
    email: str | None
    first_name: str | None
    last_name: str | None
    roles: list[str]


class SessionOut(BaseModel):
    token: str
    token_type: str = "bearer"  # noqa: S105
    refresh_interval: int = Field(description="The access token's life, in seconds")
    refresh_token: str | None = Field(description="null when it went in the cookie")
    user: UserOut


class RevokedOut(BaseModel):
    revoked_before: datetime


class PasskeyOptions(BaseModel):
    challenge_id: str
    options: dict[str, Any]


class PasskeyOut(BaseModel):
    id: uuid.UUID
    name: str
    created: datetime
    last_used: datetime | None


# ----- The cookie


def _set_cookie(response: Response, value: str, max_age: int) -> None:
    response.set_cookie(COOKIE, value, max_age=max_age, path=COOKIE_PATH, secure=get_settings().cookie_secure,
                        httponly=True, samesite="strict")


def _clear_cookie(response: Response) -> None:
    _set_cookie(response, "", 0)


def _clearing_header() -> dict[str, str]:
    """The same for a refusal, whose response is made elsewhere."""
    response = Response()
    _clear_cookie(response)
    return {"Set-Cookie": response.headers["Set-Cookie"]}


def _user_out(user: ApplicationUser) -> UserOut:
    return UserOut(guid=user.guid, username=user.username, email=user.email, first_name=user.first_name,
                   last_name=user.last_name, roles=[user.role])


def _session(response: Response, user: ApplicationUser, refresh_token: str, in_cookie: bool) -> SessionOut:
    settings = get_settings()
    if in_cookie:
        _set_cookie(response, refresh_token, settings.refresh_token_ttl_days * 24 * 3600)
    seconds = settings.access_token_ttl_seconds
    return SessionOut(token=tokens.sign("access", str(user.guid), timedelta(seconds=seconds)),
                      refresh_interval=seconds, refresh_token=None if in_cookie else refresh_token,
                      user=_user_out(user))


def _start_session(db: Session, response: Response, user: ApplicationUser, in_cookie: bool) -> SessionOut:
    refresh_token = refresh.issue(db, user)
    db.commit()
    return _session(response, user, refresh_token, in_cookie)


# ----- Sessions


@router.post("/authenticate")
def authenticate(body: SignIn, request: Request, response: Response, db: Db) -> SessionOut:
    """Sign in.  `refresh_cookie` puts the refresh token in a cookie, for a browser."""
    if body.refresh_cookie:
        require_same_origin(request)
    user = signin.check_password(db, body.username, body.password.get_secret_value(), throttle.client_address(request))
    return _start_session(db, response, user, body.refresh_cookie)


@router.post("/refresh-token")
def refresh_token(request: Request, response: Response, db: Db, cookie: RefreshCookie = None,
                  body: Annotated[RefreshIn | None, Body()] = None) -> SessionOut:
    """Exchange a refresh token, from the cookie or else the body, for a new session.  Each works once."""
    if body is None:
        require_same_origin(request)
    key = ("refresh_ip", throttle.client_address(request))
    throttle.check(db, key)
    token = body.refresh_token if body else cookie
    if not token:
        # A browser with no cookie is only one that has not signed in, not one that is guessing.
        raise NotSignedIn("Not signed in")
    try:
        user, replacement = refresh.exchange(db, token)
    except NotSignedIn as refused:
        db.rollback()
        throttle.record_failure(db, key)
        raise NotSignedIn(refused.message, {} if body else _clearing_header()) from refused
    return _session(response, user, replacement, in_cookie=body is None)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Db, bearer: Bearer, cookie: RefreshCookie = None,
           body: Annotated[RefreshIn | None, Body()] = None) -> None:
    """End the refresh token's session.  The bearer token is optional, and ends too if it is sent."""
    if body is None:
        require_same_origin(request)
        _clear_cookie(response)
    session = read_session(db, bearer)
    token = body.refresh_token if body else cookie
    if token:
        refresh.end(db, token, session[0] if session else None)
    if session:
        tokens.spend(db, session[1], "signed out")
    db.commit()


@router.post("/revoke-all")
def revoke_all(response: Response, db: Db, user: CurrentUser) -> RevokedOut:
    """Sign out everywhere: every session and token of the user's, this one included, is over."""
    signin.end_every_session(db, user)
    _clear_cookie(response)
    return RevokedOut(revoked_before=user.tokens_revoked_before or tokens.now())


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return _user_out(user)


@router.post("/change-password")
def change_password(body: ChangePassword, request: Request, response: Response, db: Db, user: CurrentUser,
                    cookie: RefreshCookie = None) -> SessionOut:
    """Set a new password.  Every other session of the user's is over, and the answer is a new one for this."""
    # A native app has no cookie, and gets its refresh token in the body.
    if cookie:
        require_same_origin(request)
    signin.change_password(db, user, body.current_password.get_secret_value(), body.new_password.get_secret_value(),
                           throttle.client_address(request))
    return _start_session(db, response, user, in_cookie=bool(cookie))


# ----- A forgotten password


@router.post("/password-reset", status_code=202)
def request_password_reset(body: ResetRequest, request: Request, db: Db, background: BackgroundTasks) -> None:
    """Email a link to set a new password.  The answer is the same whether or not the address is known."""
    for email in reset.request(db, body.email, throttle.client_address(request)):
        background.add_task(mail.send, email)


@router.post("/password-reset/check")
def check_password_reset(body: ResetToken, request: Request, db: Db) -> ResetFor:
    """Whom a link is for, if it still works."""
    return ResetFor(username=reset.check(db, body.token, throttle.client_address(request)).username)


@router.post("/password-reset/complete", status_code=204)
def complete_password_reset(body: Reset, request: Request, db: Db) -> None:
    """Set the new password.  Every session of the user's is over, and they sign in with it."""
    reset.complete(db, body.token, body.new_password.get_secret_value(), throttle.client_address(request))


# ----- Passkeys


def _passkey_out(passkey: Passkey) -> PasskeyOut:
    return PasskeyOut(id=passkey.id, name=passkey.name, created=passkey.created_at, last_used=passkey.last_used_at)


@router.post("/passkey/options")
def passkey_options() -> PasskeyOptions:
    """What a browser needs to sign in with a passkey."""
    return PasskeyOptions(**passkeys.sign_in_options())


@router.post("/passkey/authenticate")
def passkey_authenticate(body: PasskeySignIn, request: Request, response: Response, db: Db) -> SessionOut:
    if body.refresh_cookie:
        require_same_origin(request)
    user = passkeys.check(db, body.challenge_id, body.credential, throttle.client_address(request))
    return _start_session(db, response, user, body.refresh_cookie)


@router.get("/passkeys")
def list_passkeys(db: Db, user: CurrentUser) -> list[PasskeyOut]:
    return [_passkey_out(passkey) for passkey in passkeys.list_own(db, user)]


@router.post("/passkeys/options")
def new_passkey_options(body: ConfirmPassword, request: Request, db: Db, user: CurrentUser) -> PasskeyOptions:
    """What a browser needs to make a passkey."""
    return PasskeyOptions(**passkeys.creation_options(db, user, body.current_password.get_secret_value(),
                                                      throttle.client_address(request)))


@router.post("/passkeys", status_code=201)
def add_passkey(body: NewPasskey, db: Db, user: CurrentUser) -> PasskeyOut:
    return _passkey_out(passkeys.add(db, user, body.challenge_id, body.name, body.credential))


@router.delete("/passkeys/{id}", status_code=204)
def delete_passkey(id: uuid.UUID, db: Db, user: CurrentUser) -> None:
    passkeys.remove(db, user, id)
