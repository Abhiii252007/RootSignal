import json
import logging
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app.api import admin, auth, complaints, intelligence
from backend.app.core.config import Settings
from backend.app.core.security import LoginLimiter
from backend.app.db import create_database

logger = logging.getLogger("rootsignal")
MAX_REQUEST_BYTES = 3 * 1024 * 1024
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def error(status, code, message, **extra):
    return JSONResponse({"error": {"code": code, "message": message, **extra}}, status_code=status)


class RequestLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            await self.app(scope, receive, send)
            return
        buffered = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            buffered.extend(event.get("body", b""))
            if len(buffered) > MAX_REQUEST_BYTES:
                await error(413, "payload_too_large", "Request exceeds 3 MB.")(scope, receive, send)
                return
            if not event.get("more_body", False):
                break

        async def replay():
            nonlocal buffered
            if buffered is None:
                return await receive()
            body, buffered = bytes(buffered), None
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


def create_app(settings=None):
    settings = settings or Settings.load()
    app = FastAPI(
        title="RootSignal", version="1.0",
        docs_url=None if settings.secure_cookie else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.secure_cookie else "/api/openapi.json",
    )
    app.state.settings = settings
    app.state.login_limiter = LoginLimiter()
    app.state.engine, app.state.sessions = create_database(settings.database_url)

    @app.middleware("http")
    async def protect_requests(request: Request, call_next):
        start = monotonic()
        if request.url.path.startswith("/api/") and request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            origin = request.headers.get("origin")
            allowed = {settings.allowed_origin} if settings.allowed_origin else {
                str(request.base_url).rstrip("/"), "http://localhost:5173", "http://127.0.0.1:5173",
            }
            if (request.headers.get("x-rootsignal-request") != "1"
                    or request.headers.get("sec-fetch-site") == "cross-site"
                    or (origin and origin not in allowed)):
                return error(403, "origin_denied", "This request must come from the RootSignal app.")
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        logger.info(json.dumps({
            "event": "request", "method": request.method,
            "route": getattr(request.scope.get("route"), "path", "unmatched"),
            "status": response.status_code, "elapsed_ms": round((monotonic() - start) * 1000),
        }))
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        if isinstance(exc.detail, dict):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=exc.headers)
        return error(exc.status_code, "not_found" if exc.status_code == 404 else "request_failed", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        fields = {}
        for issue in exc.errors():
            path = ".".join(str(part) for part in issue["loc"][1:]) or "request"
            fields[path] = issue["msg"]
        return error(422, "invalid_input", "Check the indicated fields.", fields=fields)

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        logger.error("unhandled_request method=%s exception=%s", request.method, type(exc).__name__)
        return error(500, "server_error", "RootSignal could not complete the request.")

    @app.get("/health")
    def health():
        with app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(complaints.router)
    app.include_router(intelligence.router)

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str):
        if path == "api" or path.startswith("api/"):
            return error(404, "not_found", "API route not found.")
        if not (DIST / "index.html").is_file():
            return error(503, "frontend_unavailable", "Start the Vite development server or build the frontend.")
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})

    app.add_middleware(RequestLimit)
    return app


app = create_app()
