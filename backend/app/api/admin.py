from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from backend.app.core.http import audit, fail, get_session
from backend.app.core.security import admin_user, current_user
from backend.app.models import AuditLog, Department, User, Ward

router = APIRouter(prefix="/api")
MODELS = {"departments": Department, "wards": Ward}


class ReferenceChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=2, max_length=100)
    active: bool | None = None


class UserChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["citizen", "officer", "admin"] | None = None
    active: bool | None = None

    @field_validator("active")
    @classmethod
    def active_required_if_supplied(cls, value):
        if value is None:
            raise ValueError("Select active or inactive.")
        return value


def reference_item(row):
    return {"id": row.id, "name": row.name, "active": row.active}


def user_item(row):
    return {"id": row.id, "name": row.name, "email": row.email, "role": row.role, "active": row.active}


def reference_rows(session, model, include_inactive):
    statement = select(model).order_by(model.name)
    if not include_inactive:
        statement = statement.where(model.active.is_(True))
    return [reference_item(row) for row in session.scalars(statement)]


@router.get("/reference")
def reference(session=Depends(get_session), actor=Depends(current_user)):
    officers = []
    if actor.role in {"officer", "admin"}:
        officers = [
            {"id": row.id, "name": row.name}
            for row in session.scalars(select(User).where(
                User.active.is_(True), User.role.in_(("officer", "admin"))
            ).order_by(User.name))
        ]
    return {name: reference_rows(session, model, actor.role != "citizen")
            for name, model in MODELS.items()} | {"officers": officers}


@router.get("/admin/users")
def list_users(session=Depends(get_session), actor=Depends(admin_user)):
    return {"items": [user_item(row) for row in session.scalars(select(User).order_by(User.email))]}


@router.patch("/admin/users/{user_id}")
def change_user(user_id: int, body: UserChange, session=Depends(get_session), actor=Depends(admin_user)):
    if not body.model_dump(exclude_none=True):
        fail(422, "invalid_input", "Choose a role or account status.")
    if user_id == actor.id:
        fail(409, "account_conflict", "An administrator cannot change their own role or access.")
    if session.bind.dialect.name == "sqlite":
        # Acquire the write lock before checking privileges shared by concurrent admin requests.
        session.execute(update(User).where(User.id == actor.id).values(auth_epoch=User.auth_epoch))
    administrators = set(session.scalars(select(User.id).where(
        User.active.is_(True), User.role == "admin"
    ).order_by(User.id).with_for_update()))
    if actor.id not in administrators:
        fail(403, "forbidden", "Administrator access is required.")
    row = session.get(User, user_id, with_for_update=True)
    if not row:
        fail(404, "not_found", "User not found.")
    role = body.role if body.role is not None else row.role
    active = body.active if body.active is not None else row.active
    if row.id in administrators and len(administrators) == 1 and (role != "admin" or not active):
        fail(409, "account_conflict", "Keep one active administrator.")
    if (role, active) != (row.role, row.active):
        row.role, row.active = role, active
        row.auth_epoch += 1
        audit(session, actor, "user.updated", "user", row.id, {"role": role, "active": active})
        session.commit()
    return user_item(row)


@router.get("/admin/audit")
def audit_list(page: int = Query(1, ge=1, le=100000), page_size: int = Query(25, ge=1, le=100),
               session=Depends(get_session), actor=Depends(admin_user)):
    statement = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    rows = session.scalars(statement.offset((page - 1) * page_size).limit(page_size))
    return {
        "items": [{"id": row.id, "actor_id": row.actor_id, "action": row.action,
                   "entity_type": row.entity_type, "entity_id": row.entity_id,
                   "detail": row.detail, "created_at": row.created_at.isoformat() + "Z"} for row in rows],
        "total": session.scalar(select(func.count()).select_from(AuditLog)),
        "page": page,
        "page_size": page_size,
    }


def reference_model(collection):
    model = MODELS.get(collection)
    if model is None:
        fail(404, "not_found", "Reference collection not found.")
    return model


def commit_reference(session):
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail(409, "duplicate_name", "That name is already in use.", {"name": "Choose a unique name."})


@router.get("/admin/{collection}")
def admin_reference(collection: str, session=Depends(get_session), actor=Depends(admin_user)):
    return {"items": reference_rows(session, reference_model(collection), True)}


@router.post("/admin/{collection}", status_code=201)
def create_reference(collection: str, body: ReferenceChange, session=Depends(get_session), actor=Depends(admin_user)):
    model = reference_model(collection)
    if body.name is None:
        fail(422, "invalid_input", "Enter a name.", {"name": "Required."})
    row = model(name=body.name, active=True if body.active is None else body.active)
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        fail(409, "duplicate_name", "That name is already in use.", {"name": "Choose a unique name."})
    audit(session, actor, f"{collection}.created", collection, row.id)
    commit_reference(session)
    return reference_item(row)


def get_reference(session, collection, item_id):
    row = session.get(reference_model(collection), item_id)
    if not row:
        fail(404, "not_found", "Reference item not found.")
    return row


@router.patch("/admin/{collection}/{item_id}")
def update_reference(collection: str, item_id: int, body: ReferenceChange,
                     session=Depends(get_session), actor=Depends(admin_user)):
    row = get_reference(session, collection, item_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(row, field, value)
    audit(session, actor, f"{collection}.updated", collection, row.id)
    commit_reference(session)
    return reference_item(row)


@router.delete("/admin/{collection}/{item_id}", status_code=204, response_class=Response)
def deactivate_reference(collection: str, item_id: int, session=Depends(get_session), actor=Depends(admin_user)):
    row = get_reference(session, collection, item_id)
    row.active = False
    audit(session, actor, f"{collection}.deactivated", collection, row.id)
    commit_reference(session)
    return Response(status_code=204)
