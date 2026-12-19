"""What the API's routes depend on."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import tokens
from app.db.session import Db
from app.models import ApplicationUser
from app.services.problems import NotAllowed, NotSignedIn

_bearer = HTTPBearer(auto_error=False, description="The access token from /auth/authenticate")
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def read_session(db: Session,
                 bearer: HTTPAuthorizationCredentials | None) -> tuple[ApplicationUser, tokens.Claims] | None:
    """The user a bearer token belongs to, and the token's claims; None unless it is good right now."""
    try:
        claims = tokens.read("access", bearer.credentials if bearer else "")
    except tokens.InvalidToken:
        return None
    if tokens.is_spent(db, claims):
        return None
    user = db.scalar(select(ApplicationUser).where(ApplicationUser.guid == claims.subject))
    if user is None or not user.is_active:
        return None
    if user.tokens_revoked_before and claims.issued_at < user.tokens_revoked_before:
        return None
    return user, claims


def current_user(db: Db, bearer: Bearer) -> ApplicationUser:
    session = read_session(db, bearer)
    if session is None:
        raise NotSignedIn
    return session[0]


CurrentUser = Annotated[ApplicationUser, Depends(current_user)]


def require_same_origin(request: Request) -> None:
    """Refuse a request with the refresh cookie unless a script on the app's own origin sent it.

    Another site's form cannot set X-Requested-With, and browsers say in Sec-Fetch-Site where a request came from.
    """
    if not request.headers.get("X-Requested-With"):
        raise NotAllowed("Missing X-Requested-With header")
    if request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
        raise NotAllowed("Cross-site request")
