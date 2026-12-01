from collections import OrderedDict
from datetime import timedelta, timezone
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from backend.app.core.http import fail, get_session
from backend.app.db import utcnow
from backend.app.models import User


_PASSWORD_HASHER = PasswordHasher()
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash(token_urlsafe(32))
_SESSION_ISSUER = "rootsignal"
_SESSION_ALGORITHM = "HS256"
_COOKIE_NAME = "rootsignal_session"

DbSession = Annotated[Session, Depends(get_session)]


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    # Unknown accounts still incur an Argon2 verification.
    try:
        return _PASSWORD_HASHER.verify(
            password_hash or _DUMMY_PASSWORD_HASH, password
        ) and bool(password_hash)
    except (InvalidHashError, VerificationError):
        return False


class LoginLimiter:
    """Bounded, process-local login attempt budgets for IP and IP/account."""

    window_seconds = 300
    ip_limit = 30
    account_limit = 5
    max_keys = 10_000

    def __init__(self) -> None:
        self._attempts: OrderedDict[tuple[str, ...], tuple[float, int]] = (
            OrderedDict()
        )
        self._lock = Lock()

    def consume(self, ip: str, email: str) -> bool:
        keys = (((ip,), self.ip_limit), ((ip, email), self.account_limit))
        with self._lock:
            now = monotonic()
            while self._attempts:
                expires, _ = next(iter(self._attempts.values()))
                if expires > now:
                    break
                self._attempts.popitem(last=False)

            buckets = []
            for key, limit in keys:
                expires, count = self._attempts.get(
                    key, (now + self.window_seconds, 0)
                )
                if count >= limit:
                    return False
                buckets.append((key, expires, count))

            new_keys = sum(count == 0 for _, _, count in buckets)
            if len(self._attempts) + new_keys > self.max_keys:
                return False

            for key, expires, count in buckets:
                self._attempts[key] = (expires, count + 1)
            return True

    def clear_account(self, ip: str, email: str) -> None:
        with self._lock:
            self._attempts.pop((ip, email), None)


def set_session_cookie(
    request: Request, response: Response, user_id: int, auth_epoch: int
) -> None:
    settings = request.app.state.settings
    lifetime = timedelta(minutes=settings.session_minutes)
    now = utcnow()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    token = jwt.encode(
        {
            "iss": _SESSION_ISSUER,
            "sub": str(user_id),
            "epoch": auth_epoch,
            "iat": now,
            "exp": now + lifetime,
            "jti": token_urlsafe(16),
        },
        settings.jwt_secret,
        algorithm=_SESSION_ALGORITHM,
    )
    response.set_cookie(
        key=getattr(settings, "cookie_name", _COOKIE_NAME),
        value=token,
        max_age=int(lifetime.total_seconds()),
        path="/",
        secure=settings.secure_cookie,
        httponly=True,
        samesite="strict",
    )


def clear_session_cookie(request: Request, response: Response) -> None:
    settings = request.app.state.settings
    response.delete_cookie(
        key=getattr(settings, "cookie_name", _COOKIE_NAME),
        path="/",
        secure=settings.secure_cookie,
        httponly=True,
        samesite="strict",
    )


def current_user(request: Request, session: DbSession) -> User:
    settings = request.app.state.settings
    token = request.cookies.get(getattr(settings, "cookie_name", _COOKIE_NAME))
    if not token:
        fail(401, "unauthorized", "Sign in to continue.")

    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[_SESSION_ALGORITHM],
            issuer=_SESSION_ISSUER,
            options={"require": ["iss", "sub", "epoch", "iat", "exp", "jti"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, TypeError, ValueError):
        fail(401, "unauthorized", "Sign in to continue.")

    epoch = claims["epoch"]
    if not 0 < user_id < 2**63 or type(epoch) is not int or epoch < 0:
        fail(401, "unauthorized", "Sign in to continue.")

    user = session.get(User, user_id)
    if user is None or not user.active or user.auth_epoch != epoch:
        fail(401, "unauthorized", "Sign in to continue.")
    return user


def staff_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role not in {"officer", "admin"}:
        fail(403, "forbidden", "Staff access is required.")
    return user


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        fail(403, "forbidden", "Administrator access is required.")
    return user
