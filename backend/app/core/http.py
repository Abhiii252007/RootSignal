from fastapi import HTTPException, Request

from backend.app.models import AuditLog


def get_session(request: Request):
    with request.app.state.sessions() as session:
        yield session


def fail(status, code, message, fields=None):
    detail = {"code": code, "message": message}
    if fields:
        detail["fields"] = fields
    raise HTTPException(status_code=status, detail=detail)


def audit(session, actor, action, entity_type, entity_id=None, detail=None):
    session.add(AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
    ))
