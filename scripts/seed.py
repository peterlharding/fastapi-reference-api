"""Load the sample records into an empty development database."""

import os
import sys

from dotenv import dotenv_values
from sqlalchemy import select

from _path import ROOT
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import ApplicationUser
from sample_data import USERS, load

if get_settings().release in ("staging", "prod"):
    sys.exit(f"The sample users would be a way in: not on a {get_settings().release} release.")
password = os.environ.get("SAMPLE_PASSWORD") or dotenv_values(ROOT / ".env").get("SAMPLE_PASSWORD")
if not password:
    sys.exit("Set SAMPLE_PASSWORD in .env")

with SessionLocal() as db:
    if db.scalar(select(ApplicationUser.id).limit(1)):
        sys.exit("There are users already, so nothing was loaded.")
    load(db, password)
    db.commit()
print(f"Loaded.  Sign in as {', '.join(name for name, _ in USERS)}, with the SAMPLE_PASSWORD in .env.")
