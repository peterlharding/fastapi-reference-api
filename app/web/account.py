"""Signing in and out, and the user's own account."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.api.auth import ConfirmPassword, NewPasskey, PasskeyOptions, PasskeySignIn
from app.auth import passkeys, signin, throttle
from app.db.session import Db
from app.services.problems import Invalid, NotAllowed, NotSignedIn, Problem, Throttled
from app.web import session
from app.web.render import render
from app.web.session import PageUser

router = APIRouter()

DONE = {"password": "Password changed. Your other sessions have ended.", "added": "Passkey added.",
        "removed": "Passkey removed."}


class Next(BaseModel):
    next: str


def _in_words(problem: Problem) -> str:
    if isinstance(problem, Throttled):
        seconds = problem.retry_after
        wait = f"{seconds} second{'s' * (seconds != 1)}" if seconds < 120 else f"{round(seconds / 60)} minutes"
        return f"Too many attempts. Try again in {wait}."
    return f"{problem.message}."


# ----- Signing in and out


@router.get("/sign-in")
def sign_in_page(request: Request, db: Db, next: Annotated[str, Query(max_length=2000)] = "/") -> Response:
    onward = session.safe_next(next)
    if session.find_user(db, request):
        return RedirectResponse(onward, 303)
    return render(request, "sign_in.html", "Sign In", next=onward, username="", problem="")


@router.post("/sign-in")
def sign_in(request: Request, db: Db, username: Annotated[str, Form(max_length=255)] = "",
            password: Annotated[str, Form(max_length=1024)] = "", next: Annotated[str, Form()] = "/") -> Response:
    onward = session.safe_next(next)
    try:
        user = signin.check_password(db, username.replace("\0", ""), password, throttle.client_address(request))
    except (NotSignedIn, Throttled) as problem:
        return render(request, "sign_in.html", "Sign In", status=problem.status, next=onward, username=username,
                      problem=_in_words(problem))
    response = RedirectResponse(onward, 303)
    session.start(db, response, user)
    return response


@router.post("/sign-in/passkey/options")
def passkey_options() -> PasskeyOptions:
    return PasskeyOptions(**passkeys.sign_in_options())


@router.post("/sign-in/passkey")
def passkey_sign_in(body: PasskeySignIn, request: Request, db: Db, next: str = "/") -> Response:
    try:
        user = passkeys.check(db, body.challenge_id, body.credential, throttle.client_address(request))
    except (NotSignedIn, Throttled) as problem:
        return _refusal(problem)
    response = JSONResponse({"next": session.safe_next(next)})
    session.start(db, response, user)
    return response


@router.post("/sign-out")
def sign_out(request: Request, db: Db) -> Response:
    response = RedirectResponse("/sign-in", 303)
    session.end(db, request, response)
    return response


# ----- The account page


def _account_page(request: Request, db: Db, user: PageUser, done: str = "", problem: Problem | None = None) -> Response:
    fields = problem.fields if isinstance(problem, Invalid) else {}
    if isinstance(problem, NotAllowed):
        fields = {"current_password": problem.message}
    return render(request, "account.html", "Your account", status=problem.status if problem else 200,
                  passkeys=passkeys.list_own(db, user), done=DONE.get(done, ""), errors=fields,
                  problem=_in_words(problem) if problem and not fields else "")


@router.get("/account")
def account_page(request: Request, db: Db, user: PageUser, done: str = "") -> Response:
    return _account_page(request, db, user, done)


@router.post("/account/password")
def change_password(request: Request, db: Db, user: PageUser,
                    current_password: Annotated[str, Form(max_length=1024)] = "",
                    new_password: Annotated[str, Form()] = "") -> Response:
    try:
        signin.change_password(db, user, current_password, new_password, throttle.client_address(request))
    except (Invalid, NotAllowed, Throttled) as problem:
        db.rollback()
        return _account_page(request, db, user, problem=problem)
    response = RedirectResponse("/account?done=password", 303)
    session.start(db, response, user)
    return response


@router.post("/account/sign-out-everywhere")
def sign_out_everywhere(request: Request, db: Db, user: PageUser) -> Response:
    signin.end_every_session(db, user)
    return sign_out(request, db)


# ----- Its passkeys.  The browser's script (static/passkeys.js) calls the first two.


def _refusal(problem: Problem) -> Response:
    return JSONResponse({"detail": _in_words(problem)}, problem.status)


@router.post("/account/passkeys/options")
def new_passkey_options(body: ConfirmPassword, request: Request, db: Db, user: PageUser) -> Any:
    try:
        return passkeys.creation_options(db, user, body.current_password.get_secret_value(),
                                         throttle.client_address(request))
    except Problem as problem:
        return _refusal(problem)


@router.post("/account/passkeys")
def add_passkey(body: NewPasskey, db: Db, user: PageUser) -> Any:
    try:
        passkeys.add(db, user, body.challenge_id, body.name, body.credential)
    except Problem as problem:
        return _refusal(problem)
    return Next(next="/account?done=added")


@router.post("/account/passkeys/{id}/delete")
def remove_passkey(id: uuid.UUID, db: Db, user: PageUser) -> Response:
    passkeys.remove(db, user, id)
    return RedirectResponse("/account?done=removed", 303)
