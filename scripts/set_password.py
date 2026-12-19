"""Set a user's password, or add a user: how the first administrator gets in.

    uv run python scripts/set_password.py USERNAME
    uv run python scripts/set_password.py USERNAME --create admin

It asks for the password, so that none is left in the shell's history.
"""

import argparse
import getpass
import sys

from sqlalchemy import func, select

import _path  # noqa: F401
from app.auth.passwords import hash_password
from app.auth.roles import Role
from app.auth.tokens import now
from app.db.session import SessionLocal
from app.models import ApplicationUser
from app.services.problems import Invalid

parser = argparse.ArgumentParser(description="Set a user's password, or add a user.")
parser.add_argument("username")
parser.add_argument("--create", metavar="ROLE", choices=[role.value for role in Role],
                    help=f"add the user, with this role: {', '.join(Role)}")
arguments = parser.parse_args()

with SessionLocal() as db:
    user = db.scalar(select(ApplicationUser)
                     .where(func.lower(ApplicationUser.username) == arguments.username.lower()))
    if arguments.create and user:
        sys.exit(f"There is a user {user.username} already.")
    if not arguments.create and not user:
        sys.exit(f"There is no user {arguments.username}; add --create ROLE to make one.")
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Again: "):
        sys.exit("They are not the same.")
    try:
        hashed = hash_password(password)
    except Invalid as problem:
        sys.exit(problem.fields["password"])
    if user is None:
        user = ApplicationUser(username=arguments.username, role=arguments.create, is_active=True)
        db.add(user)
    user.password_hash = hashed
    user.tokens_revoked_before = now()
    db.commit()
    print(f"{user.username} can sign in with it, and is signed out everywhere else.")
