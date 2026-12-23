"""Setting a new password from a link sent by email, for a user who has forgotten theirs.

Asking for one says nothing of whether the address is known: the answer is always the same, and the email is sent
after it.  A link is 256 random bits, stored as a hash, and works once, for PASSWORD_RESET_MINUTES.  It stops working
when the password changes or the user's sessions are ended some other way, and when a newer one is asked for.  Using
it ends every session of the user's, and signs nobody in: they then sign in with the new password.
"""

import secrets
from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.auth import throttle
from app.auth.passwords import hash_password
from app.auth.refresh import digest
from app.auth.tokens import now
from app.core import mail
from app.core.config import get_settings
from app.identity import APP_NAME
from app.models import ApplicationUser, PasswordReset
from app.services import audit
from app.services.problems import Problem, Unavailable

NOT_VALID = "This link has expired or been used. Ask for a new one"


def request(db: Session, email: str, address: str) -> list[mail.EmailMessage]:
    """The emails to send, after answering, to the active users with this address: often one, perhaps none."""
    settings = get_settings()
    if not settings.sends_mail:
        raise Unavailable("This app cannot send email. Ask an administrator to set a new password")
    email = email.strip().lower()
    keys = (("reset_ip", address), ("reset_email", email))
    throttle.check(db, *keys)
    # Every request counts, found or not, so that nobody can fill someone's inbox.
    throttle.record_failure(db, *keys)
    users = db.scalars(select(ApplicationUser).where(func.lower(ApplicationUser.email) == email,
                                                     ApplicationUser.is_active)).all()
    emails = []
    for user in users:
        db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
        token = secrets.token_urlsafe(32)
        created = now()
        db.add(PasswordReset(user_id=user.id, token_hash=digest(token), created_at=created,
                             expires_at=created + timedelta(minutes=settings.password_reset_minutes)))
        audit.record(db, user, "ask for a password reset", "application_user", user.id)
        emails.append(mail.message(user.email or "", f"Set a new password for {APP_NAME}", f"""\
Someone, probably you, asked to set a new password for {user.username} on {APP_NAME}.

To choose one, open this link within {settings.password_reset_minutes} minutes:

{settings.password_reset_url}#token={token}

If it was not you, ignore this email: your password stays as it is.
"""))
    db.commit()
    return emails


def _find(db: Session, token: str, address: str) -> tuple[PasswordReset, ApplicationUser]:
    key = ("reset_ip", address)
    throttle.check(db, key)
    found = db.execute(
        select(PasswordReset, ApplicationUser).join(ApplicationUser, ApplicationUser.id == PasswordReset.user_id)
        .where(PasswordReset.token_hash == digest(token), PasswordReset.used_at.is_(None),
               PasswordReset.expires_at > now(), ApplicationUser.is_active,
               or_(ApplicationUser.tokens_revoked_before.is_(None),
                   PasswordReset.created_at >= ApplicationUser.tokens_revoked_before))
        .with_for_update(of=PasswordReset)).first()
    if found is None:
        db.rollback()
        throttle.record_failure(db, key)
        raise Problem(NOT_VALID)
    link, user = found
    return link, user


def check(db: Session, token: str, address: str) -> ApplicationUser:
    """The user a link is for, if it still works, so that the page can say so before a password is typed."""
    return _find(db, token, address)[1]


def complete(db: Session, token: str, new_password: str, address: str) -> None:
    """Set the new password, and end every session of the user's."""
    link, user = _find(db, token, address)
    user.password_hash = hash_password(new_password, "new_password")
    moment = now()
    user.tokens_revoked_before = moment
    link.used_at = moment
    # The address has done nothing wrong, and the user can sign in at once.
    throttle.clear(db, ("user", user.username.lower()))
    audit.record(db, user, "reset password", "application_user", user.id)
    db.commit()
