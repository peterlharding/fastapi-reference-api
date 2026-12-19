"""Reading and changing records, for the API and the website alike.

Every call says who is asking: the role is checked here, so no route can forget to, and every change is stamped and
audited in the transaction that makes it.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, ScalarSelect, Select, String, cast, func, inspect, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.roles import Access, has_role
from app.models import ApplicationUser
from app.records.spec import Field, RecordSpec, Related
from app.records.specs import ALL, BY_ROUTE
from app.records.values import INT_MAX
from app.services import audit
from app.services.problems import Conflict, Invalid, NotAllowed, NotFound

# Postgres's codes (SQLSTATE) for what a constraint refuses.
UNIQUE, FOREIGN_KEY, CHECK = "23505", "23503", "23514"


def may(actor: ApplicationUser, operation: str, access: Access) -> bool:
    return has_role(actor.role, getattr(access, operation))


def require(actor: ApplicationUser, operation: str, spec: RecordSpec) -> None:
    if not may(actor, operation, spec.access):
        raise NotAllowed(f"This needs the {getattr(spec.access, operation)} role")


# ----- Reading


def _ref_label(spec: RecordSpec, field: Field) -> ScalarSelect[Any] | None:
    """The label of the record a field names, as SQL, if its kind has one."""
    other = BY_ROUTE[field.ref or ""]
    if not other.label:
        return None
    return (select(getattr(other.model, other.label)).where(other.model.id == getattr(spec.model, field.name))
            .correlate(spec.model).scalar_subquery())


def _matches(spec: RecordSpec, words: str) -> ColumnElement[bool]:
    """Every word is somewhere in what the list shows as text."""
    texts = [cast(spec.model.id, String)]
    for field in spec.fields:
        if field.kind in ("text", "area", "choice"):
            texts.append(getattr(spec.model, field.name))
        elif field.kind == "ref" and (label := _ref_label(spec, field)) is not None:
            texts.append(label)
    condition = None
    for word in words.replace("\0", "").split():
        found = or_(*(text.icontains(word, autoescape=True) for text in texts))
        condition = found if condition is None else condition & found
    return condition if condition is not None else spec.model.id.is_not(None)


def _ordered(query: Select[Any], spec: RecordSpec, sort: str) -> Select[Any]:
    name = sort.removeprefix("-")
    if name == "id":
        column = spec.model.id
    else:
        field = next((f for f in spec.fields if f.name == name and f.kind != "image"), None)
        if field is None:
            raise Invalid({"sort": f"There is no field {name} to sort by"})
        column = getattr(spec.model, name)
        if field.kind == "ref" and (label := _ref_label(spec, field)) is not None:
            column = label
        if field.kind in ("text", "ref", "choice"):
            column = func.lower(cast(column, String))
    descending = sort.startswith("-")
    # Then by id, so that pages neither repeat nor miss a record.
    return query.order_by((column.desc() if descending else column.asc()).nulls_last(),
                          spec.model.id.desc() if descending else spec.model.id)


def list_records(db: Session, actor: ApplicationUser, spec: RecordSpec, *, q: str = "", sort: str = "",
                 limit: int, offset: int = 0) -> tuple[Sequence[Any], int]:
    """A page of the records, and how many there are in all."""
    require(actor, "read", spec)
    query = select(spec.model)
    if q.strip():
        query = query.where(_matches(spec, q))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    return db.scalars(_ordered(query, spec, sort or spec.sort).limit(limit).offset(offset)).all(), total


def get_record(db: Session, actor: ApplicationUser, spec: RecordSpec, record_id: int) -> Any:
    require(actor, "read", spec)
    row = db.get(spec.model, record_id) if 0 < record_id <= INT_MAX else None
    if row is None:
        raise NotFound(f"There is no {spec.noun} {record_id}")
    return row


def list_related(db: Session, actor: ApplicationUser, spec: RecordSpec, record_id: int,
                 related: Related) -> Sequence[Any]:
    other = BY_ROUTE[related.route]
    require(actor, "read", other)
    row = get_record(db, actor, spec, record_id)
    query = select(other.model).where(getattr(other.model, related.column) == row.id)
    return db.scalars(_ordered(query, other, other.sort)).all()


def ref_labels(db: Session, spec: RecordSpec, rows: Sequence[Any] | None = None) -> dict[str, dict[int, str]]:
    """For each field that names another record, the labels by id: those the rows use, or all there are to choose."""
    found = {}
    for field in spec.fields:
        if field.kind == "ref":
            other = BY_ROUTE[field.ref or ""]
            query = select(other.model)
            if rows is not None:
                query = query.where(other.model.id.in_({getattr(row, field.name) for row in rows}))
            found[field.name] = {row.id: other.heading(row) for row in db.scalars(_ordered(query, other, other.sort))}
    return found


# ----- Changing


def create_record(db: Session, actor: ApplicationUser, spec: RecordSpec, values: dict[str, Any]) -> Any:
    require(actor, "write", spec)
    return _write(db, actor, spec, spec.model(), values)


def update_record(db: Session, actor: ApplicationUser, spec: RecordSpec, record_id: int, values: dict[str, Any]) -> Any:
    """Replace every editable field."""
    require(actor, "write", spec)
    return _write(db, actor, spec, get_record(db, actor, spec, record_id), values)


def _write(db: Session, actor: ApplicationUser, spec: RecordSpec, row: Any, values: dict[str, Any]) -> Any:
    values = dict(values)
    new = row.id is None
    actor_id = actor.id
    if spec.rules:
        spec.rules.before_write(db, actor, row, values)
    for name, value in values.items():
        setattr(row, name, value)
    changed = sorted(attribute.key for attribute in inspect(row).attrs if attribute.history.has_changes())
    if changed or new:
        row.updated_by_id = actor_id
        if new:
            row.created_by_id = actor_id
            db.add(row)
        try:
            db.flush()
            audit.record(db, actor, "create" if new else "update", spec.model.__tablename__, row.id,
                         "" if new else ", ".join(changed))
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise _refusal(spec, values, error) from error
    db.refresh(row)     # the trigger's updated_at
    return row


def delete_record(db: Session, actor: ApplicationUser, spec: RecordSpec, record_id: int) -> None:
    require(actor, "delete", spec)
    row = get_record(db, actor, spec, record_id)
    if spec.rules:
        spec.rules.before_delete(db, actor, row)
    description = spec.heading(row)
    db.delete(row)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise _still_used(db, spec, record_id, error) from error
    audit.record(db, actor, "delete", spec.model.__tablename__, record_id, description)
    db.commit()


def _refusal(spec: RecordSpec, values: dict[str, Any], error: IntegrityError) -> Exception:
    """What a constraint's refusal means to the user, beside the field it is about."""
    diagnosis = getattr(error.orig, "diag", None)
    name = getattr(diagnosis, "constraint_name", None) or ""
    if name in spec.checks:
        return Invalid(dict([spec.checks[name]]))
    # <table>_<column>_<kind>, see db/schema/0004_library.sql
    column = name.removeprefix(f"{spec.model.__tablename__}_").rpartition("_")[0]
    field = next((f for f in spec.fields if f.name == column), None)
    code = getattr(error.orig, "sqlstate", None)
    if field and code == UNIQUE:
        return Invalid({column: f"Another {spec.noun} has this already"})
    if field and code == FOREIGN_KEY:
        return Invalid({column: f"There is no {BY_ROUTE[field.ref or ''].noun} {values[column]}"})
    if field and code == CHECK:
        return Invalid({column: "This is not allowed"})
    return error


def _still_used(db: Session, spec: RecordSpec, record_id: int, error: IntegrityError) -> Exception:
    """Who still needs the record: 'The author has 2 books'."""
    table = getattr(getattr(error.orig, "diag", None), "table_name", None)
    for other in ALL:
        for field in other.fields:
            if other.model.__tablename__ == table and field.ref == spec.route:
                count = db.scalar(select(func.count()).select_from(other.model)
                                  .where(getattr(other.model, field.name) == record_id))
                return Conflict(f"The {spec.noun} has {count} {other.noun if count == 1 else other.nouns}")
    return Conflict(f"The {spec.noun} is still in use")
