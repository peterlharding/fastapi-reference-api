"""Every table.  A model must be imported here for the migrations and tests to know of it."""

from app.models.audit import AuditLog
from app.models.auth import LoginAttempt, Passkey, PasswordReset, RefreshToken, SpentToken
from app.models.base import Base
from app.models.library import Author, Book, Loan
from app.models.user import ApplicationUser
from app.models.web_session import WebSession  # website

__all__ = [
    "ApplicationUser",
    "AuditLog",
    "Author",
    "Base",
    "Book",
    "Loan",
    "LoginAttempt",
    "Passkey",
    "PasswordReset",
    "RefreshToken",
    "SpentToken",
    "WebSession",  # website
]
