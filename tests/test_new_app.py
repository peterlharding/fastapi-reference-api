"""bin/new-app makes an app that is complete and clean, with the website and without."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.version import ROOT

# The machine's own git settings and this app's environment kept out of it.
ENVIRONMENT = {name: value for name, value in os.environ.items() if name not in ("VIRTUAL_ENV", "ENV_FILE")} | {
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}


def run(*command: str, cwd: Path, **environment: str) -> str:
    done = subprocess.run(command, cwd=cwd, env=ENVIRONMENT | environment, capture_output=True, text=True, check=False)  # noqa: S603
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.mark.parametrize("api_only", [False, True], ids=["with the website", "API only"])
def test_a_new_app(tmp_path: Path, api_only: bool) -> None:
    target = tmp_path / "stock-api"
    options = ["--api-only"] if api_only else []
    run(str(ROOT / "bin" / "new-app"), str(target), 'The "Stock" API', "Keeps stock", "--port", "8681",
        "--db-port", "5480", *options, cwd=ROOT)

    assert run("git", "status", "--short", cwd=target) == ""
    run("bin/release", "check", cwd=target)
    run(sys.executable, "-m", "ruff", "check", ".", cwd=target)
    # Its own name everywhere, and nothing of this repository's but where it came from.
    everything = run("git", "grep", "-niE", r"fastapi.reference|8700|547[01]|new-app|<!-- ", "--", ":!uv.lock",
                     cwd=target).splitlines()
    assert [line for line in everything if "tarted from" not in line and "react-admin-reference" not in line] == []
    settings = (target / ".env.example").read_text()
    assert "API_PORT=8681" in settings
    assert ("http://localhost:8181,http://localhost:8681" in settings) is not api_only
    # Every file a document names is there.
    for document in [target / "CLAUDE.md", target / "README.md", *(target / "docs").rglob("*.md")]:
        for name in re.findall(r"`((?:app|bin|db|deploy|docs|scripts|tests)/[\w./-]+)`", document.read_text()):
            assert (target / name).exists(), f"{document.name} names {name}"

    # The migrations are one line from the first to the last, whichever were left out.
    history = run(sys.executable, "-m", "alembic", "-c", "db/alembic.ini", "history", cwd=target)
    last = ("0004" if api_only else "0005", "0006")
    assert re.findall(r"^(\w+) -> (\w+) \(head\)", history, re.MULTILINE) == [last]
    assert "<base> -> 0001" in history

    website = run("git", "ls-files", cwd=target).count("web")
    assert (website == 0) is api_only
    routes = run(sys.executable, "-c", "from app.main import app; from app.identity import APP_NAME as n;"
                 "print(n, app.url_path_for('me'), any(getattr(r, 'name', '') == 'static' for r in app.routes))",
                 cwd=target, ENV_FILE="", DB_NAME="x", DB_USER="x", DB_PASSWORD="x", JWT_SECRET="x" * 32,
                 APP_ORIGINS="https://app.example.com")
    assert routes.strip() == f'The "Stock" API /api/v1/auth/me {not api_only}'
