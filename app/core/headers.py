"""The security headers of every response, whatever made it."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_ALWAYS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

# What is not a page has nothing to load or run, even if a browser is made to open it as one.
_NOT_A_PAGE = {"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; sandbox"}

# FastAPI's own pages of the API's documentation, which load their scripts from a CDN.  Development only (API_DOCS).
_DOCS = {"Content-Security-Policy": "default-src 'self'; img-src 'self' data: https://fastapi.tiangolo.com; "
                                    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                                    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; worker-src blob:; "
                                    "frame-ancestors 'none'"}
DOCS_PATHS = ("/docs",)


def headers_for(path: str) -> dict[str, str]:
    headers = _ALWAYS | (_DOCS if path in DOCS_PATHS else _NOT_A_PAGE)
    return headers | ({"Cache-Control": "no-store"} if path.startswith("/api/") else {})


class SecurityHeaders:
    """Adds the headers a response does not set itself; the website's pages set stricter ones (app/web/render.py)."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in headers_for(scope["path"]).items():
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)
