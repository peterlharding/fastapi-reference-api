import tempfile
from dataclasses import dataclass
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

ORIGIN = "https://app.example.com"
PASSWORD = "a password for the tests"

# Where the app writes the emails it sends.
MAIL_DIR = tempfile.mkdtemp(prefix="mail-")

# What the React app sends with a request that uses the refresh cookie.
FROM_APP = {"X-Requested-With": "XMLHttpRequest", "Sec-Fetch-Site": "same-origin"}


@dataclass
class Api:
    """The API as a signed-in user calls it."""

    client: TestClient
    session: dict[str, Any]

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.session['token']}"}

    def __call__(self, method: str, path: str, body: Any = None, **headers: str) -> Response:
        return self.client.request(method, f"/api/v1{path}", json=body, headers=self.headers | headers)


def authenticate(client: TestClient, username: str, password: str = PASSWORD, **body: Any) -> Response:
    return client.post("/api/v1/auth/authenticate", json={"username": username, "password": password, **body},
                       headers=FROM_APP)


def sign_in(client: TestClient, username: str, password: str = PASSWORD, **body: Any) -> Api:
    response = authenticate(client, username, password, **body)
    assert response.status_code == 200, response.text
    return Api(client, response.json())


def messages(response: Response) -> dict[str, str]:
    """The messages of a 422, by field."""
    assert response.status_code == 422, response.text
    return {str(problem["loc"][-1]): problem["msg"] for problem in response.json()["detail"]}


def sent_mail() -> list[EmailMessage]:
    """The emails sent since the last call, oldest first."""
    files = sorted(Path(MAIL_DIR).glob("*.eml"), key=lambda file: file.stat().st_mtime_ns)
    emails = [message_from_bytes(file.read_bytes(), policy=policy.default) for file in files]
    for file in files:
        file.unlink()
    return emails  # type: ignore[return-value]
