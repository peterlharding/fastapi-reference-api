"""Write a development .env from .env.example, with random secrets.  Leaves one that exists alone."""

import secrets
import sys

from _path import ROOT

target = ROOT / ".env"
if target.exists():
    sys.exit(".env exists already")

lines = []
for line in (ROOT / ".env.example").read_text().splitlines():
    name, _, value = line.partition("=")
    if name in ("JWT_SECRET", "DB_PASSWORD") and not value:
        line = f"{name}={secrets.token_urlsafe(32)}"
    elif name == "SAMPLE_PASSWORD" and not value:
        line = f"{name}={secrets.token_urlsafe(12)}"
    lines.append(line)
target.touch(mode=0o600)
target.write_text("\n".join(lines) + "\n")
print("Wrote .env, with secrets of its own.")
