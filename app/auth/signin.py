"""Signing in and looking after one's own account: the rules that the API and the website share.

Neither starts a session here, as each has its own kind: tokens (app/api/auth.py) or a cookie (app/web/session.py).
"""

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import throttle
from app.auth.passwords import hash_password, needs_rehash, rehash, verify_password
from app.auth.tokens import now
from app.models import ApplicationUser
from app.services import audit
from app.services.problems import NotAllowed, NotSignedIn

logger = logging.getLogger(__name__)


def check_password(db: Session, username: str, password: str, address: str) -> ApplicationUser:
    """The user who signs in with these, or one refusal for every reason, so as not to say which usernames exist."""
    username = username.strip().lower()
    keys = (("ip", address), ("user", username))
    throttle.check(db, *keys)
    user = db.scalar(select(ApplicationUser).where(func.lower(ApplicationUser.username) == username))
    right = verify_password(password, user.password_hash if user else None)
    if not user or not right or not user.is_active:
        throttle.record_failure(db, *keys)
        logger.warning("sign-in refused from %s", address)
        raise NotSignedIn("Invalid username or password")
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = rehash(password)
    throttle.clear(db, *keys)
    signed_in(db, user, "password")
    return user


def signed_in(db: Session, user: ApplicationUser, how: str) -> None:
    user.last_login_date = now()
    audit.record(db, user, "sign in", "application_user", user.id, how)
    db.commit()


def confirm_password(db: Session, user: ApplicationUser, password: str, address: str) -> None:
    """Make sure that whoever is at the keyboard knows the password.  A wrong one is no 401: the session is fine."""
    keys = (("ip", address), ("user", user.username.lower()))
    throttle.check(db, *keys)
    if not verify_password(password, user.password_hash):
        throttle.record_failure(db, *keys)
        raise NotAllowed("That is not your current password")
    throttle.clear(db, *keys)


def change_password(db: Session, user: ApplicationUser, current: str, new: str, address: str) -> None:
    """Set a new password, which ends every session; the caller starts the user a new one."""
    confirm_password(db, user, current, address)
    user.password_hash = hash_password(new, "new_password")
    user.tokens_revoked_before = now()
    audit.record(db, user, "change password", "application_user", user.id)
    db.commit()


def end_every_session(db: Session, user: ApplicationUser) -> None:
    user.tokens_revoked_before = now()
    audit.record(db, user, "sign out everywhere", "application_user", user.id)
    db.commit()
