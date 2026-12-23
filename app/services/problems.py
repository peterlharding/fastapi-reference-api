"""What can go wrong, said once for the API and the website.

The services raise these; the API answers with the status and {"detail": ...} (app/api/errors.py), and the website
with a page, or with the form and its messages (app/web).  Messages are for the user, and have no full stop.
"""


class Problem(Exception):
    status = 400

    def __init__(self, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.headers = headers or {}


class NotSignedIn(Problem):
    """No session, or not a valid one.  Only this is a 401, as it makes a client renew its session."""

    status = 401

    def __init__(self, message: str = "Not signed in, or the session has ended", headers: dict[str, str] | None = None):
        super().__init__(message, {"WWW-Authenticate": "Bearer", **(headers or {})})


class NotAllowed(Problem):
    status = 403


class NotFound(Problem):
    status = 404


class Conflict(Problem):
    """The change does not fit the other data."""

    status = 409


class Invalid(Problem):
    """Values that cannot be saved: a message for each field at fault."""

    status = 422

    def __init__(self, fields: dict[str, str]):
        super().__init__("; ".join(f"{name}: {message}" for name, message in fields.items()))
        self.fields = fields


class Unavailable(Problem):
    """Something the app has not been set up to do, such as send email."""

    status = 503


class Throttled(Problem):
    status = 429

    def __init__(self, retry_after: int):
        super().__init__("Too many attempts", {"Retry-After": str(retry_after)})
        self.retry_after = retry_after
