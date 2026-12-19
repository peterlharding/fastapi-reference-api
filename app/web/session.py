"""The website's sessions.

A page is loaded by plain navigation, which cannot carry the API's bearer token, so a browser holds a random token in
a cookie no script can read, and the database its hash.  A session lasts WEB_SESSION_HOURS, or until signing out,
"sign out everywhere", a new password, or the account being made inactive.
"""

import secrets
from datetime import timedelta
from typing import Annotated
from urllib.parse import quote, urlsplit

from fastapi import Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.refresh import digest
from app.auth.tokens import now
from app.core.config import get_settings
from app.db.session import Db
from app.identity import APP_SLUG
from app.models import ApplicationUser, WebSession
from app.services.problems import NotAllowed, Problem

# With __Host- a browser takes the cookie over HTTPS only, from this host only, so no other subdomain can set it.
COOKIE = f"{'__Host-' if get_settings().cookie_secure else ''}{APP_SLUG}_session"


class SignInRequired(Problem):
    """Answered with the sign-in page (site.py), which then goes on to the page that was asked for."""

    status = 401


def start(db: Session, response: Response, user: ApplicationUser) -> None:
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(hours=get_settings().web_session_hours)
    started = now()
    db.add(WebSession(user_id=user.id, token_hash=digest(token), started_at=started, expires_at=started + lifetime))
    db.commit()
    _set_cookie(response, token, int(lifetime.total_seconds()))


def end(db: Session, request: Request, response: Response) -> None:
    db.execute(delete(WebSession).where(WebSession.token_hash == digest(request.cookies.get(COOKIE, ""))))
    db.commit()
    _set_cookie(response, "", 0)


def _set_cookie(response: Response, value: str, max_age: int) -> None:
    # Lax, not Strict: a link to a page from an email or another site should find the user signed in.
    response.set_cookie(COOKIE, value, max_age=max_age, path="/", secure=get_settings().cookie_secure, httponly=True,
                        samesite="lax")


def find_user(db: Session, request: Request) -> ApplicationUser | None:
    token = request.cookies.get(COOKIE)
    session = db.scalar(select(WebSession).where(WebSession.token_hash == digest(token))) if token else None
    if session is None or session.expires_at <= now():
        return None
    user = db.get_one(ApplicationUser, session.user_id)
    if not user.is_active or (user.tokens_revoked_before and session.started_at < user.tokens_revoked_before):
        return None
    return user


def check_origin(request: Request) -> None:
    """Refuse a form or script of another site's: the cookie would come with it.  Every route depends on this."""
    if request.method in ("GET", "HEAD"):
        return
    # Browsers say where a request came from; an older one at least sends Origin with a form.
    site = request.headers.get("Sec-Fetch-Site")
    host = urlsplit(request.headers.get("Origin", "")).netloc
    if not (site == "same-origin" if site else host and host == request.headers.get("Host")):
        raise NotAllowed("This form must be sent from this site")


def page_user(request: Request, db: Db) -> ApplicationUser:
    user = find_user(db, request)
    if user is None:
        raise SignInRequired("Please sign in")
    request.state.user = user       # for the page's menu
    return user


PageUser = Annotated[ApplicationUser, Depends(page_user)]


def sign_in_url(request: Request) -> str:
    """The sign-in page, remembering the page asked for if it can be loaded again."""
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return "/sign-in" if request.method != "GET" or path == "/" else f"/sign-in?next={quote(path, safe='')}"


def safe_next(path: str) -> str:
    """Where to go after signing in: a page of this site, whatever the address bar was made to say."""
    # Browsers take "//host" and "/\host" for another site, and drop tabs and line breaks.
    parts = urlsplit(path)
    local = path.startswith("/") and not path.startswith("//") and not parts.scheme and not parts.netloc
    return path if local and "\\" not in path and path.isprintable() else "/"
