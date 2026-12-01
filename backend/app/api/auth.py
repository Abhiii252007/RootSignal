import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.http import audit, fail, get_session
from backend.app.core.security import (
    clear_session_cookie,
    current_user,
    hash_password,
    set_session_cookie,
    verify_password,
)
from backend.app.models import User


class AuthRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handle_auth_request(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError as exc:
                # Use only known field names. Validation details may contain credentials.
                allowed = {"email", "name", "password", "current_password", "new_password"}
                fields = {}
                for error in exc.errors():
                    location = error["loc"]
                    field = location[1] if len(location) == 2 else None
                    if field in allowed and error["type"] != "extra_forbidden":
                        fields[field] = "Enter a valid value."
                fail(422, "invalid_input", "Check the request fields.", fields or None)

        return handle_auth_request


router = APIRouter(prefix="/api/auth", tags=["auth"], route_class=AuthRoute)
_email_pattern = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
_min_password_length = 12
_max_password_length = 128

DbSession = Annotated[Session, Depends(get_session)]
SignedInUser = Annotated[User, Depends(current_user)]
Password = Annotated[str, Field(min_length=1, max_length=_max_password_length)]


class AuthInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LoginInput(AuthInput):
    email: str
    password: Password


class RegisterInput(LoginInput):
    name: str


class ProfileInput(AuthInput):
    name: str


class PasswordInput(AuthInput):
    current_password: Password
    new_password: Password


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    role: str
    active: bool


def normalized_email(value: str) -> str:
    value = value.strip().lower()
    if (
        len(value) > 254
        or len(value.partition("@")[0]) > 64
        or not _email_pattern.fullmatch(value)
    ):
        fail(422, "invalid_input", "Check the request fields.", {"email": "Enter a valid email address."})
    return value


def normalized_name(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 160 or not value.isprintable():
        fail(422, "invalid_input", "Check the request fields.", {"name": "Enter a name of 1 to 160 printable characters."})
    return value


def validate_new_password(password: str, field: str) -> None:
    if len(password) < _min_password_length or not password.strip() or "\0" in password:
        fail(
            422,
            "invalid_input",
            "Check the request fields.",
            {field: f"Use at least {_min_password_length} characters, including a non-space character, and omit null characters."},
        )


def find_user(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


@router.post("/register", response_model=UserResponse)
def register(body: RegisterInput, session: DbSession) -> UserResponse:
    email = normalized_email(body.email)
    name = normalized_name(body.name)
    validate_new_password(body.password, "password")
    if find_user(session, email) is not None:
        fail(409, "email_taken", "An account already uses this email.")

    user = User(email=email, name=name, password_hash=hash_password(body.password), role="citizen")
    session.add(user)
    try:
        session.flush()
        result = UserResponse.model_validate(user)
        audit(session, user, "auth.register", "user", user.id)
        session.commit()
    except IntegrityError:
        session.rollback()
        if find_user(session, email) is not None:
            fail(409, "email_taken", "An account already uses this email.")
        raise
    return result


@router.post("/login", response_model=UserResponse)
def login(body: LoginInput, request: Request, response: Response, session: DbSession) -> UserResponse:
    email = normalized_email(body.email)
    ip = request.client.host if request.client else "unknown"
    limiter = request.app.state.login_limiter
    if not limiter.consume(ip, email):
        fail(429, "rate_limited", "Too many sign-in attempts. Try again in a few minutes.")

    user = find_user(session, email)
    valid = verify_password(body.password, user.password_hash if user else None)
    if not valid or user is None or not user.active:
        fail(401, "invalid_credentials", "Email or password is incorrect.")

    result = UserResponse.model_validate(user)
    epoch = user.auth_epoch
    audit(session, user, "auth.login", "user", user.id)
    session.commit()
    set_session_cookie(request, response, result.id, epoch)
    limiter.clear_account(ip, email)
    return result


@router.post("/logout", status_code=204)
def logout(request: Request, user: SignedInUser, session: DbSession) -> Response:
    audit(session, user, "auth.logout", "user", user.id)
    session.commit()
    response = Response(status_code=204)
    clear_session_cookie(request, response)
    return response


@router.get("/me", response_model=UserResponse)
def get_profile(user: SignedInUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
def update_profile(body: ProfileInput, user: SignedInUser, session: DbSession) -> UserResponse:
    name = normalized_name(body.name)
    if name != user.name:
        user.name = name
        audit(session, user, "auth.profile_updated", "user", user.id)
        session.commit()
    return UserResponse.model_validate(user)


@router.post("/password", status_code=204)
def change_password(
    body: PasswordInput, request: Request, user: SignedInUser, session: DbSession
) -> Response:
    validate_new_password(body.new_password, "new_password")
    if not verify_password(body.current_password, user.password_hash):
        fail(401, "invalid_credentials", "Current password is incorrect.")
    if body.new_password == body.current_password:
        fail(422, "invalid_input", "Choose a different password.", {"new_password": "Enter a different password."})

    user_id = user.id
    next_epoch = user.auth_epoch + 1
    # A concurrent password or access change must keep its own epoch and credentials.
    result = session.execute(
        update(User)
        .where(
            User.id == user_id,
            User.active.is_(True),
            User.auth_epoch == user.auth_epoch,
            User.password_hash == user.password_hash,
        )
        .values(password_hash=hash_password(body.new_password), auth_epoch=next_epoch)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        fail(409, "account_conflict", "Account access changed. Sign in and try again.")
    audit(session, user, "auth.password_changed", "user", user_id)
    session.commit()
    response = Response(status_code=204)
    set_session_cookie(request, response, user_id, next_epoch)
    return response
