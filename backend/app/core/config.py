import os
import secrets
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    secure_cookie: bool
    allowed_origin: str | None
    cookie_name: str = "rootsignal_session"
    session_minutes: int = 90

    @classmethod
    def load(cls):
        load_dotenv()
        production = os.getenv("APP_ENV", "development") == "production"
        database_url = os.getenv("DATABASE_URL")
        jwt_secret = os.getenv("JWT_SECRET")
        origin = os.getenv("APP_ORIGIN")
        if production and not origin and os.getenv("RENDER") == "true":
            origin = os.getenv("RENDER_EXTERNAL_URL")
        if production and (
            not database_url
            or not database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://"))
            or not jwt_secret
            or len(jwt_secret) < 32
            or not origin
            or not origin.startswith("https://")
        ):
            raise RuntimeError("Production requires a PostgreSQL DATABASE_URL, JWT_SECRET of at least 32 characters, and HTTPS APP_ORIGIN.")
        return cls(
            database_url=database_url or "sqlite:///./rootsignal.db",
            jwt_secret=jwt_secret or secrets.token_urlsafe(48),
            secure_cookie=production,
            allowed_origin=origin.rstrip("/") if origin else None,
        )
