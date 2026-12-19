"""Rendering a page: the templates, what every one of them can use, and the headers pages carry."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import Request, Response
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.core.version import app_version
from app.identity import APP_NAME
from app.records.specs import ALL
from app.services.records import may

HERE = Path(__file__).parent

# The same as the React reference's: nothing inline and nothing from another site, so script that gets into a page
# does not run; and with Trusted Types, no script can make HTML from a string either.
PAGE_HEADERS = {
    "Content-Security-Policy": "; ".join([
        "default-src 'none'", "script-src 'self'", "style-src 'self'", "img-src 'self' data:", "connect-src 'self'",
        "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
        "require-trusted-types-for 'script'", "trusted-types 'none'",
    ]),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=(), "
                          "publickey-credentials-create=(self), publickey-credentials-get=(self)",
    # Not kept by the browser, so that Back shows nothing after signing out.
    "Cache-Control": "no-store",
}

# Everything is escaped, and a name a page misspells is an error rather than a blank.
templates = Jinja2Templates(env=Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True,
                                            undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True))


def show_date(value: date | datetime | None) -> str:
    """4 Mar 2019, or with the time for a moment, in the server's time zone."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.astimezone()
        return f"{value.day} {value:%b %Y, %H:%M}"
    return f"{value.day} {value:%b %Y}"


def show_money(value: Decimal | None) -> str:
    return "" if value is None else f"{value:,.2f}"


templates.env.filters |= {"date": show_date, "money": show_money}


def render(request: Request, template: str, title: str, *, status: int = 200, **values: Any) -> Response:
    """The page, with the menu of what its user may see."""
    user = getattr(request.state, "user", None)
    context = {
        "app_name": APP_NAME, "version": app_version(), "title": title, "user": user, "path": request.url.path,
        "menu": [spec for spec in ALL if user and may(user, "read", spec.access)], "done": "", **values,
    }
    return templates.TemplateResponse(request, template, context, status_code=status, headers=PAGE_HEADERS)
