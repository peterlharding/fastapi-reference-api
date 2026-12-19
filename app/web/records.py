"""The pages of every kind of record, made from its spec: the list, one record, adding, editing and deleting.

They need no script: a list is searched, sorted and paged by its address.
"""

import math
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from starlette.datastructures import FormData

from app.db.session import Db
from app.records.spec import RecordSpec
from app.records.specs import ALL, BY_ROUTE
from app.records.values import body_model, checked
from app.services import records
from app.services.problems import Conflict, Invalid, Problem
from app.web.render import render
from app.web.session import PageUser

PAGE_SIZE = 25

# What a page says after a change sent the browser to it.  The address holds the key, never the words.
DONE = {"added": "Added", "saved": "Saved", "deleted": "Deleted"}


async def _read_form(request: Request) -> FormData:
    return await request.form()


# Read here so that the routes themselves are plain functions, which FastAPI runs on threads: the database calls in
# them would otherwise hold up every other request.
Form = Annotated[FormData, Depends(_read_form)]
Done = Annotated[str, Query(max_length=20)]


def _go(path: str, done: str) -> Response:
    return RedirectResponse(f"{path}?{urlencode({'done': done})}", 303)


def _values(spec: RecordSpec, form: FormData) -> dict[str, Any]:
    """The form as the API's body: a box left empty or unticked is not sent as a value."""
    values: dict[str, Any] = {name: value for name, value in form.items() if name != "action"}
    for field in spec.editable:
        if field.kind == "bool":
            values[field.name] = field.name in form
    return values


def _add_pages(router: APIRouter, spec: RecordSpec) -> None:
    body = body_model(spec)
    base = f"/{spec.route}"

    def form_page(request: Request, db: Db, row: Any, shown: dict[str, Any],
                  problem: Problem | None = None) -> Response:
        fields = problem.fields if isinstance(problem, Invalid) else {}
        return render(request, "edit.html", f"Edit {spec.heading(row)}" if row else f"Add {spec.noun}",
                      status=problem.status if problem else 200, spec=spec, row=row, shown=shown, errors=fields,
                      problem=problem.message if problem and not fields else "",
                      choices=records.ref_labels(db, spec), cancel=f"{base}/{row.id}" if row else base)

    def save(request: Request, db: Db, user: PageUser, record_id: int | None, form: FormData) -> Response:
        values = _values(spec, form)
        try:
            if record_id is None:
                row = records.create_record(db, user, spec, checked(body, values))
                return _go(f"{base}/{row.id}", "added")
            records.update_record(db, user, spec, record_id, checked(body, values))
            return _go(f"{base}/{record_id}", "saved")
        except (Invalid, Conflict) as problem:
            db.rollback()
            row = None if record_id is None else records.get_record(db, user, spec, record_id)
            # What was typed is shown again, but for a password.
            return form_page(request, db, row, {k: v for k, v in values.items() if k != "password"}, problem)

    def require(user: PageUser, operation: str) -> None:
        records.require(user, operation, spec)

    @router.get(base)
    def list_page(
        request: Request, db: Db, user: PageUser, done: Done = "",
        q: Annotated[str, Query(max_length=200)] = "", sort: str = "",
        page: Annotated[int, Query(ge=1, le=10**6)] = 1,
    ) -> Response:
        sort = sort or spec.sort
        rows, total = records.list_records(db, user, spec, q=q, sort=sort, limit=PAGE_SIZE,
                                           offset=(page - 1) * PAGE_SIZE)
        pages = max(1, math.ceil(total / PAGE_SIZE))
        if page > pages:
            return RedirectResponse(f"{base}?{urlencode({'q': q, 'sort': sort, 'page': pages})}", 303)

        def link(**changes: Any) -> str:
            now = {"q": q, "sort": "" if sort == spec.sort else sort, "page": "", **changes}
            chosen = {name: value for name, value in now.items() if value}
            return f"{base}?{urlencode(chosen)}" if chosen else base

        return render(request, "list.html", spec.title, spec=spec, rows=rows, total=total, page=page, pages=pages,
                      first=(page - 1) * PAGE_SIZE + 1, q=q, sort=sort, link=link,
                      labels=records.ref_labels(db, spec, rows),
                      may_write=records.may(user, "write", spec.access), done=DONE.get(done, ""))

    @router.get(f"{base}/new")
    def new_page(request: Request, db: Db, user: PageUser) -> Response:
        require(user, "write")
        return form_page(request, db, None, {field.name: field.initial() for field in spec.editable})

    @router.post(f"{base}/new")
    def add(request: Request, db: Db, user: PageUser, form: Form) -> Response:
        return save(request, db, user, None, form)

    @router.get(f"{base}/{{id}}")
    def view_page(request: Request, id: int, db: Db, user: PageUser, done: Done = "") -> Response:
        row = records.get_record(db, user, spec, id)
        related = []
        for part in spec.related:
            other = BY_ROUTE[part.route]
            if records.may(user, "read", other.access):
                found = records.list_related(db, user, spec, id, part)
                related.append({
                    "title": part.title, "spec": other, "fields": [other.field(name) for name in part.fields],
                    "rows": found, "labels": records.ref_labels(db, other, found),
                    "total": sum(getattr(r, part.total) or 0 for r in found) if part.total else None})
        return render(request, "view.html", spec.heading(row), spec=spec, row=row, related=related,
                      labels=records.ref_labels(db, spec, [row]), done=DONE.get(done, ""),
                      may_write=records.may(user, "write", spec.access),
                      may_delete=records.may(user, "delete", spec.access))

    @router.get(f"{base}/{{id}}/edit")
    def edit_page(request: Request, id: int, db: Db, user: PageUser) -> Response:
        require(user, "write")
        row = records.get_record(db, user, spec, id)
        return form_page(request, db, row, {field.name: getattr(row, field.name) for field in spec.editable})

    @router.post(f"{base}/{{id}}/edit")
    def edit(request: Request, id: int, db: Db, user: PageUser, form: Form) -> Response:
        return save(request, db, user, id, form)

    @router.get(f"{base}/{{id}}/delete")
    def delete_page(request: Request, id: int, db: Db, user: PageUser) -> Response:
        require(user, "delete")
        row = records.get_record(db, user, spec, id)
        return render(request, "delete.html", f"Delete {spec.heading(row)}?", spec=spec, row=row, problem="")

    @router.post(f"{base}/{{id}}/delete")
    def delete(request: Request, id: int, db: Db, user: PageUser) -> Response:
        try:
            records.delete_record(db, user, spec, id)
        except Conflict as problem:
            db.rollback()
            row = records.get_record(db, user, spec, id)
            return render(request, "delete.html", f"Delete {spec.heading(row)}?", status=problem.status, spec=spec,
                          row=row, problem=problem.message)
        return _go(base, "deleted")


router = APIRouter()
for _spec in ALL:
    _add_pages(router, _spec)
