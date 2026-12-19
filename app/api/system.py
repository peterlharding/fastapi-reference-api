"""Whether the app is up, and which versions are running."""

import logging

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser
from app.core.version import app_version
from app.db.session import Db

logger = logging.getLogger(__name__)

health_router = APIRouter(tags=["system"])
router = APIRouter(tags=["system"])


class Health(BaseModel):
    status: str


class InstanceMetadata(BaseModel):
    app_version: str
    db_version: str


@health_router.get("/health")
def health(db: Db, response: Response) -> Health:
    """For a monitor: 503 while the database cannot be reached.  It says no more, as anyone can ask."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("the database cannot be reached")
        response.status_code = 503
        return Health(status="unavailable")
    return Health(status="ok")


def database_version(db: Db) -> str:
    """The newest migration the database has had."""
    return db.scalar(text("SELECT version_num FROM alembic_version")) or ""


@router.get("/instance-metadata")
def instance_metadata(db: Db, user: CurrentUser) -> InstanceMetadata:
    return InstanceMetadata(app_version=app_version(), db_version=database_version(db))
