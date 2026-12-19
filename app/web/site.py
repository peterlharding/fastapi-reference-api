"""Adding the website to the app."""

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.web import account, records
from app.web.render import HERE, render
from app.web.session import PageUser, SignInRequired, check_origin, sign_in_url

home = APIRouter()


@home.get("/")
def home_page(request: Request, user: PageUser) -> Response:
    return render(request, "home.html", "Home")


def error_page(request: Request, status: int, message: str, headers: dict[str, str]) -> Response:
    title, text = {
        404: ("Not found", "There is nothing at this address."),
        422: ("That did not work", "Something in the address or the form is not right."),
    }.get(status, ("Not allowed" if status == 403 else "Something went wrong", f"{message.rstrip('.')}."))
    page = render(request, "error.html", title, status=status, message=text)
    for name, value in headers.items():
        page.headers.setdefault(name, value)
    return page


def install(app: FastAPI) -> None:
    for router in (home, account.router, records.router):
        app.include_router(router, include_in_schema=False, dependencies=[Depends(check_origin)])
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.state.error_page = error_page

    @app.exception_handler(SignInRequired)
    def sign_in_required(request: Request, error: SignInRequired) -> Response:
        return RedirectResponse(sign_in_url(request), 303)
