"""The rules about users that their fields cannot say."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.auth.roles import Role
from app.auth.tokens import now
from app.models import ApplicationUser
from app.services.problems import Conflict, Invalid


class UserRules:

    def before_write(self, db: Session, actor: ApplicationUser, row: ApplicationUser, values: dict[str, Any]) -> None:
        password = values.pop("password", None)
        if password is not None:
            row.password_hash = hash_password(password.get_secret_value())
            row.tokens_revoked_before = now()   # whoever knew the old one is out
        elif row.id is None:
            raise Invalid({"password": "A value is needed"})
        if row.id is not None and not (values["role"] == Role.ADMIN and values["is_active"]):
            _keep_an_admin(db, row)

    def before_delete(self, db: Session, actor: ApplicationUser, row: ApplicationUser) -> None:
        if row.id == actor.id:
            raise Conflict("You cannot delete your own account")
        _keep_an_admin(db, row)


def _keep_an_admin(db: Session, leaving: ApplicationUser) -> None:
    """Refuse to lose the last administrator, as nobody could then make another."""
    # Locked, so that two administrators cannot remove each other at the same moment.
    admins = db.scalars(select(ApplicationUser.id)
                        .where(ApplicationUser.role == Role.ADMIN, ApplicationUser.is_active)
                        .order_by(ApplicationUser.id).with_for_update()).all()
    if list(admins) == [leaving.id]:
        raise Conflict("There must be at least one active administrator")
