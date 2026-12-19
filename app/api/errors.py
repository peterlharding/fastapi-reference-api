"""How every failure is answered: {"detail": ...} from the API, and a page from the website."""

import logging
from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.headers import headers_for
from app.records.values import message
from app.services.problems import Invalid, Problem

logger = logging.getLogger(__name__)

# A page for the status and message; the website sets one as app.state.error_page.
type ErrorPage = Callable[[Request, int, str, dict[str, str]], Response]


def install(app: FastAPI) -> None:
    app.state.error_page = None

    def answer(request: Request, status: int, detail: object, headers: dict[str, str] | None = None) -> Response:
        error_page: ErrorPage | None = app.state.error_page
        if error_page and not request.url.path.startswith("/api/"):
            return error_page(request, status, str(detail), headers or {})
        return JSONResponse({"detail": detail}, status, headers)

    @app.exception_handler(Problem)
    def problem(request: Request, error: Problem) -> Response:
        if isinstance(error, Invalid):
            details = [{"loc": ["body", name], "msg": text} for name, text in error.fields.items()]
            return answer(request, error.status, details)
        return answer(request, error.status, error.message, error.headers)

    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, error: RequestValidationError) -> Response:
        # Without the input FastAPI adds: it could be a password, and would end up in somebody's log.
        return answer(request, 422, [{"loc": list(e["loc"]), "msg": message(e)} for e in error.errors()])

    @app.exception_handler(HTTPException)
    def http(request: Request, error: HTTPException) -> Response:
        return answer(request, error.status_code, error.detail, dict(error.headers or {}))

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception) -> Response:
        # The error itself goes to the log.  This answer is made outside the middleware, so it takes its headers here.
        return answer(request, 500, "Something went wrong. Please try again", headers_for(request.url.path))
