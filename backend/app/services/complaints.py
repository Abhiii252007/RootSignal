"""Complaint queries and transactional write operations."""

import csv
import io
import re
from datetime import date, datetime, time, timezone
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, defer

from backend.app.core.http import audit, fail
from backend.app.db import utcnow
from backend.app.models import Complaint, ComplaintComment, ComplaintStatusHistory, Department, User, Ward

Status = Literal["open", "in_progress", "resolved", "reopened"]
ComplaintSort = Literal["newest", "oldest", "status"]
STATUSES = {"open", "in_progress", "resolved", "reopened"}
MAX_TEXT_LENGTH = 10_000
MAX_COMMENT_LENGTH = 4_000
# Leave space for multipart framing under the app's 3 MiB request limit.
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ID = 2_147_483_647
COMPLAINT_FIELDS = (
    "id", "citizen_id", "department_id", "ward_id", "assignee_id", "text",
    "status", "created_at", "updated_at", "resolved_at", "cluster_id",
    "repeat_of_id", "attachment_name",
)
CSV_REQUIRED_FIELDS = {"text", "ward", "department", "email"}
CSV_FIELDS = CSV_REQUIRED_FIELDS | {"date", "status", "resolved_date"}
ATTACHMENT_TYPES = {
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
    "jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    "pdf": ("application/pdf", b"%PDF-"),
}


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.isoformat() + "Z"


def parse_date(value: str, *, end_of_day: bool = False) -> datetime:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return datetime.combine(date.fromisoformat(value), time.max if end_of_day else time.min)
    if not re.match(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", value):
        raise ValueError("Use an ISO date or timestamp.")
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(timezone.utc).replace(tzinfo=None)
    return timestamp


def _date_filter(value: str | None, field: str) -> datetime | None:
    if value is not None:
        try:
            return parse_date(value, end_of_day=field == "date_to")
        except (ValueError, OverflowError):
            fail(422, "invalid_input", "Invalid date filter.", {field: "Use an ISO date or timestamp."})
    return None


def _visible_complaints(actor: User):
    conditions = [Complaint.deleted_at.is_(None)]
    if actor.role == "citizen":
        conditions.append(Complaint.citizen_id == actor.id)
    return conditions


def filtered_complaints(
    actor: User, *, q: str | None = None, status: Status | None = None,
    ward_id: int | None = None, department_id: int | None = None,
    cluster_id: int | None = None, repeat_only: bool = False,
    date_from: str | None = None, date_to: str | None = None,
    sort: ComplaintSort = "newest",
):
    start = _date_filter(date_from, "date_from")
    end = _date_filter(date_to, "date_to")
    if start is not None and end is not None and start > end:
        fail(422, "invalid_input", "Invalid date range.", {"date_to": "Must be on or after date_from."})

    statement = select(Complaint).where(*_visible_complaints(actor))
    if q and q.strip():
        statement = statement.where(Complaint.text.icontains(q.strip(), autoescape=True))
    for column, value in (
        (Complaint.status, status), (Complaint.ward_id, ward_id),
        (Complaint.department_id, department_id), (Complaint.cluster_id, cluster_id),
    ):
        if value is not None:
            statement = statement.where(column == value)
    if repeat_only:
        statement = statement.where(Complaint.repeat_of_id.is_not(None))
    if start is not None:
        statement = statement.where(Complaint.created_at >= start)
    if end is not None:
        statement = statement.where(Complaint.created_at <= end)

    newest = (Complaint.created_at.desc(), Complaint.id.desc())
    order = {
        "newest": newest,
        "oldest": (Complaint.created_at.asc(), Complaint.id.asc()),
        "status": (Complaint.status.asc(), *newest),
    }
    return statement.options(defer(Complaint.attachment_data)).order_by(*order[sort])


def _serialize_complaint(complaint: Complaint) -> dict:
    payload = {field: getattr(complaint, field) for field in COMPLAINT_FIELDS}
    for field in ("created_at", "updated_at", "resolved_at"):
        payload[field] = iso_utc(payload[field])
    return payload


def _complaint_payloads(session: Session, actor: User, complaints: list[Complaint]) -> list[dict]:
    payloads = [_serialize_complaint(complaint) for complaint in complaints]
    if actor.role == "citizen":
        linked_ids = {item["repeat_of_id"] for item in payloads} - {None}
        visible_links = set()
        if linked_ids:
            visible_links = set(session.scalars(select(Complaint.id).where(
                *_visible_complaints(actor), Complaint.id.in_(linked_ids),
            )))
        for item in payloads:
            if item["repeat_of_id"] not in visible_links:
                item["repeat_of_id"] = None
    return payloads


def complaint_payload(session: Session, actor: User, complaint: Complaint) -> dict:
    return _complaint_payloads(session, actor, [complaint])[0]


def list_complaints(session: Session, actor: User, statement, page: int, page_size: int) -> dict:
    ids = statement.with_only_columns(Complaint.id).order_by(None).subquery()
    total = session.scalar(select(func.count()).select_from(ids))
    complaints = []
    offset = (page - 1) * page_size
    if offset < total:
        complaints = list(session.scalars(statement.offset(offset).limit(page_size)))
    return {"items": _complaint_payloads(session, actor, complaints), "total": total,
            "page": page, "page_size": page_size}


def _locked_complaints(session: Session, actor: User, ids: set[int]) -> list[Complaint]:
    conditions = [*_visible_complaints(actor), Complaint.id.in_(ids)]
    statement = select(Complaint).where(*conditions).order_by(Complaint.id)
    if session.get_bind().dialect.name == "sqlite":
        # SQLite serializes writes. Take the write lock before checking ticket state.
        lock = update(Complaint).where(*conditions).values(updated_at=Complaint.updated_at)
        try:
            session.execute(lock.execution_options(synchronize_session=False))
        except OperationalError as exc:
            error_code = getattr(exc.orig, "sqlite_errorcode", 0)
            if (error_code & 0xFF) in (5, 6):  # SQLITE_BUSY or SQLITE_LOCKED
                fail(409, "conflict", "The complaint is being updated. Please retry.")
            raise
    else:
        statement = statement.with_for_update()
    statement = statement.options(defer(Complaint.attachment_data)).execution_options(populate_existing=True)
    complaints = list(session.scalars(statement))
    if len(complaints) != len(ids):
        fail(404, "not_found", "Complaint not found.")
    return complaints


def get_complaint(session: Session, actor: User, complaint_id: int, *, attachment: bool = False) -> Complaint:
    statement = select(Complaint).where(*_visible_complaints(actor), Complaint.id == complaint_id)
    if not attachment:
        statement = statement.options(defer(Complaint.attachment_data))
    complaint = session.scalar(statement)
    if complaint is None:
        fail(404, "not_found", "Complaint not found.")
    return complaint


def complaint_detail(session: Session, actor: User, complaint_id: int) -> dict:
    complaint = get_complaint(session, actor, complaint_id)
    payload = complaint_payload(session, actor, complaint)
    comments = session.scalars(select(ComplaintComment).where(
        ComplaintComment.complaint_id == complaint.id,
    ).order_by(ComplaintComment.created_at, ComplaintComment.id))
    history = session.execute(
        select(ComplaintStatusHistory, User.name)
        .join(User, User.id == ComplaintStatusHistory.actor_id)
        .where(ComplaintStatusHistory.complaint_id == complaint.id)
        .order_by(ComplaintStatusHistory.created_at, ComplaintStatusHistory.id)
    )
    payload["comments"] = [_comment_payload(comment) for comment in comments]
    payload["status_history"] = [
        {"id": entry.id, "actor_id": entry.actor_id, "actor_name": name, "previous_status": entry.previous_status,
         "status": entry.status, "created_at": iso_utc(entry.created_at)}
        for entry, name in history
    ]
    return payload


def _comment_payload(comment: ComplaintComment) -> dict:
    return {"id": comment.id, "author_id": comment.author_id, "text": comment.text,
            "created_at": iso_utc(comment.created_at)}


def _require_reference(session: Session, model, identifier: int, field: str) -> None:
    if session.scalar(select(model.id).where(model.id == identifier, model.active.is_(True))) is None:
        fail(422, "invalid_input", "Invalid reference.", {field: "Select an active entry."})


def _require_assignee(session: Session, assignee_id: int | None) -> None:
    if assignee_id is None:
        return
    assignee = session.scalar(select(User.id).where(
        User.id == assignee_id, User.active.is_(True), User.role.in_(("officer", "admin")),
    ))
    if assignee is None:
        fail(422, "invalid_input", "Invalid assignee.", {"assignee_id": "Select an active staff account."})


def _status_history(
    session: Session, actor: User, complaint_id: int, previous_status: str | None,
    status: str, when: datetime,
) -> None:
    session.add(ComplaintStatusHistory(
        complaint_id=complaint_id, actor_id=actor.id, previous_status=previous_status,
        status=status, created_at=when,
    ))


def _insert_complaint(
    session: Session, actor: User, *, citizen_id: int, text: str, ward_id: int,
    department_id: int, created_at: datetime, status: Status = "open",
    resolved_at: datetime | None = None, source_row: int | None = None,
) -> Complaint:
    complaint = Complaint(
        citizen_id=citizen_id, text=text, ward_id=ward_id, department_id=department_id,
        status=status, created_at=created_at, updated_at=resolved_at or created_at, resolved_at=resolved_at,
    )
    session.add(complaint)
    session.flush()
    _status_history(session, actor, complaint.id, None, status, resolved_at or created_at)
    if source_row is None:
        audit(session, actor, "complaint.create", "complaint", complaint.id)
    else:
        audit(session, actor, "complaint.import", "complaint", complaint.id, {"row": source_row})
    return complaint


def create_complaint(session: Session, actor: User, text: str, department_id: int, ward_id: int) -> dict:
    _require_reference(session, Department, department_id, "department_id")
    _require_reference(session, Ward, ward_id, "ward_id")
    complaint = _insert_complaint(
        session, actor, citizen_id=actor.id, text=text, ward_id=ward_id,
        department_id=department_id, created_at=utcnow(),
    )
    payload = complaint_payload(session, actor, complaint)
    session.commit()
    return payload


def _require_open_for_citizen(actor: User, complaint: Complaint) -> None:
    if actor.role == "citizen" and complaint.status != "open":
        fail(403, "forbidden", "Citizens can edit complaints only while they are open.")


def _apply_changes(session: Session, actor: User, complaint: Complaint, changes: dict, action: str) -> bool:
    changed = {key: value for key, value in changes.items() if getattr(complaint, key) != value}
    if not changed:
        return False
    previous_status = complaint.status
    when = utcnow()
    for key, value in changed.items():
        setattr(complaint, key, value)
    if "status" in changed:
        complaint.resolved_at = when if complaint.status == "resolved" else None
        _status_history(session, actor, complaint.id, previous_status, complaint.status, when)
    complaint.updated_at = when
    details = {"fields": list(changed)}
    if "status" in changed:
        details.update(previous_status=previous_status, status=complaint.status)
    audit(session, actor, action, "complaint", complaint.id, details)
    return True


def update_complaint(session: Session, actor: User, complaint_id: int, changes: dict) -> dict:
    complaint = _locked_complaints(session, actor, {complaint_id})[0]
    _require_open_for_citizen(actor, complaint)
    if actor.role == "citizen" and changes.keys() & {"status", "assignee_id"}:
        fail(403, "forbidden", "Only staff can change status or assignment.")
    for field, model in (("department_id", Department), ("ward_id", Ward)):
        if field in changes and changes[field] != getattr(complaint, field):
            _require_reference(session, model, changes[field], field)
    if "assignee_id" in changes and changes["assignee_id"] != complaint.assignee_id:
        _require_assignee(session, changes["assignee_id"])
    _apply_changes(session, actor, complaint, changes, "complaint.update")
    payload = complaint_payload(session, actor, complaint)
    session.commit()
    return payload


def bulk_update(session: Session, actor: User, ids: set[int], changes: dict) -> dict:
    complaints = _locked_complaints(session, actor, ids)
    if "assignee_id" in changes:
        _require_assignee(session, changes["assignee_id"])
    updated = sum(_apply_changes(session, actor, complaint, changes, "complaint.bulk_update")
                  for complaint in complaints)
    session.commit()
    return {"updated": updated}


def delete_complaint(session: Session, actor: User, complaint_id: int) -> None:
    complaint = _locked_complaints(session, actor, {complaint_id})[0]
    complaint.deleted_at = complaint.updated_at = utcnow()
    audit(session, actor, "complaint.delete", "complaint", complaint.id)
    session.commit()


def add_comment(session: Session, actor: User, complaint_id: int, text: str) -> dict:
    complaint = _locked_complaints(session, actor, {complaint_id})[0]
    when = utcnow()
    comment = ComplaintComment(complaint_id=complaint.id, author_id=actor.id, text=text, created_at=when)
    complaint.updated_at = when
    session.add(comment)
    session.flush()
    audit(session, actor, "complaint.comment", "complaint", complaint.id, {"comment_id": comment.id})
    payload = _comment_payload(comment)
    session.commit()
    return payload


def _validate_attachment(filename: str, content_type: str, data: bytes) -> tuple[str, str]:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or len(name) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        fail(422, "invalid_input", "Invalid attachment filename.", {"file": "Use a valid filename."})
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    expected = ATTACHMENT_TYPES.get(extension)
    if expected:
        mime, signature = expected
        if content_type in {"", "application/octet-stream", mime} and data.startswith(signature):
            return name, mime
    fail(422, "invalid_input", "Unsupported or invalid attachment.", {"file": "Upload a PNG, JPEG, or PDF."})


def save_attachment(
    session: Session, actor: User, complaint_id: int, filename: str, content_type: str, data: bytes,
) -> dict:
    complaint = _locked_complaints(session, actor, {complaint_id})[0]
    _require_open_for_citizen(actor, complaint)
    name, mime = _validate_attachment(filename, content_type, data)
    complaint.attachment_name = name
    complaint.attachment_content_type = mime
    complaint.attachment_data = data
    complaint.updated_at = utcnow()
    audit(session, actor, "complaint.attachment", "complaint", complaint.id, {"size": len(data), "type": mime})
    payload = complaint_payload(session, actor, complaint)
    session.commit()
    return payload


def load_attachment(session: Session, actor: User, complaint_id: int) -> tuple[str, str, bytes]:
    complaint = get_complaint(session, actor, complaint_id, attachment=True)
    if not complaint.attachment_name or complaint.attachment_data is None:
        fail(404, "not_found", "Attachment not found.")
    mime = complaint.attachment_content_type
    if mime not in {item[0] for item in ATTACHMENT_TYPES.values()}:
        mime = "application/octet-stream"
    return complaint.attachment_name, mime, complaint.attachment_data


def _spreadsheet_cell(value):
    if isinstance(value, str):
        if value.startswith(("\t", "\r", "\n")) or re.match(r"^[\s\ufeff\u200b]*[=+\-@＝＋－＠]", value):
            return "'" + value
    return value


def export_csv(session: Session, statement) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(COMPLAINT_FIELDS)
    for complaint in session.scalars(statement.execution_options(yield_per=250)):
        payload = _serialize_complaint(complaint)
        writer.writerow([_spreadsheet_cell(payload[field]) for field in COMPLAINT_FIELDS])
    return output.getvalue().encode("utf-8-sig")


def _csv_reference(session: Session, model, name: str, label: str) -> int:
    matches = session.execute(select(model.id, model.name).where(
        model.active.is_(True), (model.name == name) | (func.lower(model.name) == name.lower()),
    )).all()
    if len(matches) == 1:
        return matches[0].id
    for match in matches:
        if match.name == name:
            return match.id
    raise ValueError(f"Select a valid active {label} by name.")


def _import_row(session: Session, actor: User, values: dict[str, str], row: int) -> None:
    text = values["text"]
    if not text or len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"Text must contain 1 to {MAX_TEXT_LENGTH} characters.")
    if not values["email"]:
        raise ValueError("Email is required.")
    citizen_id = session.scalar(select(User.id).where(
        User.email == values["email"].lower(), User.role == "citizen",
    ))
    if citizen_id is None:
        raise ValueError("Email must match an existing citizen account.")
    ward_id = _csv_reference(session, Ward, values["ward"], "ward")
    department_id = _csv_reference(session, Department, values["department"], "department")

    date_value = values.get("date")
    resolved_value = values.get("resolved_date")
    status = (values.get("status") or ("resolved" if resolved_value else "open")).lower().replace(" ", "_")
    if status not in STATUSES:
        raise ValueError("Status must be open, in_progress, resolved, or reopened.")
    if resolved_value and status != "resolved":
        raise ValueError("Resolved date requires resolved status.")
    try:
        resolved = parse_date(resolved_value) if resolved_value else None
        created = parse_date(date_value) if date_value else (resolved or utcnow())
    except (ValueError, OverflowError) as exc:
        raise ValueError("Date and resolved date must use ISO dates or timestamps.") from exc
    if resolved is not None and resolved < created:
        raise ValueError("Resolved date cannot precede the complaint date.")
    if status == "resolved" and resolved is None:
        resolved = created
    _insert_complaint(
        session, actor, citizen_id=citizen_id, text=text, ward_id=ward_id, department_id=department_id,
        created_at=created, status=status, resolved_at=resolved, source_row=row,
    )


def import_csv(session: Session, actor: User, data: bytes) -> dict:
    try:
        contents = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        fail(422, "invalid_input", "Upload a UTF-8 CSV file.")
    reader = csv.reader(io.StringIO(contents, newline=""), strict=True)
    try:
        header = [name.strip().lower() for name in next(reader, [])]
    except csv.Error:
        fail(422, "invalid_input", "Invalid CSV header.")
    if not CSV_REQUIRED_FIELDS <= set(header) <= CSV_FIELDS or len(header) != len(set(header)):
        fail(422, "invalid_input", "CSV requires text, ward, department, and email columns. "
             "Optional columns are date, status, and resolved_date.")

    imported = 0
    errors = []
    while True:
        row = reader.line_num + 1
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error:
            errors.append({"row": row, "message": "Malformed CSV record."})
            continue
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) != len(header) or any("\x00" in cell for cell in cells):
            errors.append({"row": row, "message": "CSV record has an invalid field or column count."})
            continue
        try:
            _import_row(session, actor, dict(zip(header, (cell.strip() for cell in cells))), row)
            session.commit()
        except ValueError as exc:
            session.rollback()
            errors.append({"row": row, "message": str(exc)})
        except IntegrityError:
            session.rollback()
            errors.append({"row": row, "message": "A referenced record changed. Check the row and retry."})
        else:
            imported += 1
    return {"imported": imported, "errors": errors}
