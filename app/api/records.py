"""The routes of every kind of record, made from its spec."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, PlainSerializer, create_model

from app.api.deps import CurrentUser
from app.db.session import Db
from app.records.spec import Field, RecordSpec, Related
from app.records.specs import ALL, BY_ROUTE
from app.records.values import body_model
from app.services import records

# Exact in the database and while it is worked with; a JSON number for the client.
Money = Annotated[Decimal, PlainSerializer(float, return_type=float)]

_TYPES: dict[str, Any] = {"int": int, "ref": int, "money": Money, "date": date, "datetime": datetime, "bool": bool}


def _out_model(spec: RecordSpec) -> type[BaseModel]:
    """A record as the API gives it.  Only what its spec names ever gets out, so a new column stays in until listed."""
    def type_of(field: Field) -> Any:
        kind = _TYPES.get(field.kind, str)
        return kind if field.required or field.kind == "bool" else kind | None

    extra: dict[str, Any] = {"guid": (uuid.UUID, ...)} if hasattr(spec.model, "guid") else {}
    return create_model(f"{spec.noun.capitalize()}Out", __config__=ConfigDict(from_attributes=True),
                        id=(int, ...), **extra, **{field.name: (type_of(field), ...) for field in spec.fields})


_OUT = {spec.route: _out_model(spec) for spec in ALL}


def _add_routes(router: APIRouter, spec: RecordSpec) -> None:
    Body: Any = body_model(spec)
    Out: Any = _OUT[spec.route]
    path, one = f"/{spec.route}", f"/{spec.route}/{{id}}"

    @router.get(path, response_model=list[Out], summary=f"List {spec.nouns}")
    def list_all(
        db: Db, user: CurrentUser, response: Response,
        q: Annotated[str, Query(max_length=200, description="Words to look for")] = "",
        sort: Annotated[str, Query(description="A field to sort by; -field for the other way")] = "",
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        offset: Annotated[int, Query(ge=0, le=2**31)] = 0,
    ) -> Sequence[Any]:
        """The X-Total-Count header has how many there are in all."""
        rows, total = records.list_records(db, user, spec, q=q, sort=sort, limit=limit, offset=offset)
        response.headers["X-Total-Count"] = str(total)
        return rows

    @router.post(path, response_model=Out, status_code=201, summary=f"Add a record: {spec.noun}")
    def create(body: Body, db: Db, user: CurrentUser) -> Any:
        return records.create_record(db, user, spec, dict(body))

    @router.get(one, response_model=Out, summary=f"Get a record: {spec.noun}")
    def get(id: int, db: Db, user: CurrentUser) -> Any:
        return records.get_record(db, user, spec, id)

    @router.put(one, response_model=Out, summary=f"Replace a record: {spec.noun}")
    def update(id: int, body: Body, db: Db, user: CurrentUser) -> Any:
        """Every editable field is replaced, so one left out loses its value."""
        return records.update_record(db, user, spec, id, dict(body))

    @router.delete(one, status_code=204, summary=f"Delete a record: {spec.noun}")
    def delete(id: int, db: Db, user: CurrentUser) -> None:
        records.delete_record(db, user, spec, id)

    for related in spec.related:
        _add_related(router, spec, related)


def _add_related(router: APIRouter, spec: RecordSpec, related: Related) -> None:
    other = BY_ROUTE[related.route]
    Out: Any = _OUT[other.route]

    @router.get(f"/{spec.route}/{{id}}/{related.route}", response_model=list[Out],
                summary=f"List the {other.nouns} of one {spec.noun}")
    def list_related(id: int, db: Db, user: CurrentUser) -> Sequence[Any]:
        return records.list_related(db, user, spec, id, related)


def record_router() -> APIRouter:
    router = APIRouter()
    for spec in ALL:
        section = APIRouter(tags=[spec.route])
        _add_routes(section, spec)
        router.include_router(section)
    return router
