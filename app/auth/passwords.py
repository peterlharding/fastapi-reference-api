"""Password hashing, with argon2id."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.services.problems import Invalid

# No rules about the characters used: length is what counts.  The most bounds the work of hashing.
MIN_LENGTH = 12
MAX_LENGTH = 1024

_hasher = PasswordHasher()

# Checked when there is no such user, so that the answer takes as long as for a wrong password.
_NOBODY = _hasher.hash("nobody has this password")


def hash_password(password: str, field: str = "password") -> str:
    """The password's hash, if it is long enough; `field` is where the message goes if not."""
    if len(password) < MIN_LENGTH:
        raise Invalid({field: f"Use at least {MIN_LENGTH} characters"})
    if len(password) > MAX_LENGTH:
        raise Invalid({field: f"Use at most {MAX_LENGTH} characters"})
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Whether the password is right; without a hash it never is, but takes as long."""
    try:
        _hasher.verify(password_hash or _NOBODY, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def rehash(password: str) -> str:
    """A new hash of a password that has just been right, whatever today's rules say about its length."""
    return _hasher.hash(password)


def needs_rehash(password_hash: str) -> bool:
    """Whether the hash was made with weaker settings than today's."""
    return _hasher.check_needs_rehash(password_hash)
