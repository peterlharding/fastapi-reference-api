"""The roles, each able to do what the ones before it can."""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    EDITOR = "editor"
    MANAGER = "manager"
    ADMIN = "admin"


_RANK = {role: rank for rank, role in enumerate(Role)}


def has_role(role: str, minimum: Role) -> bool:
    """Whether a user with this role may do what needs the minimum.  An unknown role may do nothing."""
    return role in _RANK and _RANK[Role(role)] >= _RANK[minimum]


@dataclass(frozen=True)
class Access:
    """The role each operation on a kind of record needs."""

    read: Role
    write: Role
    delete: Role
