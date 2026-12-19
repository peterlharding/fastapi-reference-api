"""The app's settings, from the environment or the .env file at the repository's root (.env.example lists them).

A setting that would make the app unsafe stops it from starting, with the reason.
"""

import os
from functools import cache
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

from app.core.version import ROOT

# RFC 7518, section 3.2: a key for HS256 is at least as long as the hash it makes.
JWT_SECRET_MIN_BYTES = 32

# A comma-separated setting.  NoDecode, or pydantic-settings would expect JSON.
Names = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    # ENV_FILE names another file, or none when it is empty, which is how the tests ignore a developer's own.
    model_config = SettingsConfigDict(env_file=os.environ.get("ENV_FILE", str(ROOT / ".env")) or None, extra="ignore")

    release: Literal["dev", "test", "staging", "prod"] = "prod"

    # ----- Database

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: SecretStr
    db_pool_size: int = 10

    # ----- Where the app is reached

    # Every origin browsers use it from, e.g. https://app.example.com.  Passkeys are accepted from these only.
    app_origins: Names

    # Requests for another host are refused.  The origins' own hosts are always allowed.
    allowed_hosts: Names = []

    # Origins of other sites whose scripts may call the API.  They sign in with bearer tokens only, as the refresh
    # cookie is for the app's own origin, and usually there are none.
    cors_origins: Names = []

    # The site passkeys belong to; the first origin's host unless given.  Changing it makes every passkey useless.
    passkey_rp_id: str = ""

    # False only where a browser reaches the app over plain HTTP, in development.
    cookie_secure: bool = True

    # Serve /docs and /openapi.json.
    api_docs: bool = False

    # ----- Signing in

    jwt_secret: SecretStr
    access_token_ttl_seconds: int = Field(900, ge=60, le=3600)
    refresh_token_ttl_days: int = Field(90, ge=1)
    refresh_reuse_leeway_seconds: int = Field(60, ge=0)
    web_session_hours: int = Field(12, ge=1)  # website

    # Failed sign-ins (app/auth/throttle.py).
    auth_throttle_free_attempts: int = 5
    auth_throttle_base_seconds: int = 1
    auth_throttle_max_seconds: int = 900
    auth_throttle_window_seconds: int = 900

    # ----- Retention (scripts/prune.py)

    audit_log_retention_days: int = 0  # 0 keeps it all

    @field_validator("app_origins", "allowed_hosts", "cors_origins", mode="before")
    @classmethod
    def split(cls, value: object) -> object:
        return [name.strip() for name in value.split(",") if name.strip()] if isinstance(value, str) else value

    @field_validator("app_origins", "cors_origins")
    @classmethod
    def check_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            parts = urlsplit(origin)
            if parts.scheme not in ("http", "https") or not parts.netloc or origin != f"{parts.scheme}://{parts.netloc}":
                raise ValueError(f"{origin!r} is not an origin such as https://app.example.com")
        return origins

    @field_validator("jwt_secret")
    @classmethod
    def check_secret(cls, secret: SecretStr) -> SecretStr:
        if len(secret.get_secret_value().encode()) < JWT_SECRET_MIN_BYTES:
            raise ValueError(f"must be at least {JWT_SECRET_MIN_BYTES} bytes; `make env` writes one")
        return secret

    @model_validator(mode="after")
    def check_together(self) -> Self:
        if not self.app_origins:
            raise ValueError("APP_ORIGINS must name at least one origin")
        hosts = [urlsplit(origin).hostname or "" for origin in self.app_origins]
        self.passkey_rp_id = self.passkey_rp_id or hosts[0]
        self.allowed_hosts = sorted({*self.allowed_hosts, *hosts})
        if self.release in ("staging", "prod"):
            if not self.cookie_secure:
                raise ValueError(f"COOKIE_SECURE cannot be off on a {self.release} release")
            if any(origin.startswith("http:") for origin in self.app_origins + self.cors_origins):
                raise ValueError(f"every origin must be https on a {self.release} release")
        return self

    @property
    def database_url(self) -> URL:
        return URL.create("postgresql+psycopg", self.db_user, self.db_password.get_secret_value(),
                          self.db_host, self.db_port, self.db_name)


@cache
def get_settings() -> Settings:
    return Settings()
