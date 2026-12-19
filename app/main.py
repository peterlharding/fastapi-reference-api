"""The app: uvicorn app.main:app (`make dev`)."""

from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import auth, covers, errors, system
from app.api.records import record_router
from app.core.config import get_settings
from app.core.headers import SecurityHeaders
from app.core.version import app_version
from app.identity import APP_DESCRIPTION, APP_NAME
from app.web import site  # website


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=APP_NAME, description=APP_DESCRIPTION, version=app_version(), redoc_url=None,
                  openapi_url="/openapi.json" if settings.api_docs else None)      # without it there is no /docs either

    api = APIRouter(prefix="/api/v1")
    api.include_router(auth.router)
    api.include_router(system.router)
    api.include_router(record_router())
    app.include_router(api)
    app.include_router(covers.router)
    app.include_router(system.health_router)

    errors.install(app)
    site.install(app)  # website

    # The last added is the first to see a request.
    if settings.cors_origins:
        # Without credentials: another site's scripts send a bearer token, never the refresh cookie.
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                           allow_methods=["GET", "POST", "PUT", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"],
                           expose_headers=["Retry-After", "X-Total-Count"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts, www_redirect=False)
    app.add_middleware(SecurityHeaders)
    return app


app = create_app()
