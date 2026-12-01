"""HTTP endpoints for the RootSignal complaint queue."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Path, Query, Response, UploadFile
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy.orm import Session

from backend.app.core.http import fail, get_session
from backend.app.core.security import admin_user, current_user, staff_user
from backend.app.models import User
from backend.app.services import complaints

router = APIRouter(prefix="/api/complaints", tags=["complaints"])

Database = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]
StaffUser = Annotated[User, Depends(staff_user)]
AdminUser = Annotated[User, Depends(admin_user)]
ComplaintId = Annotated[int, Path(gt=0, le=complaints.MAX_ID)]
ReferenceId = Annotated[int, Field(gt=0, le=complaints.MAX_ID)]
BodyId = Annotated[int, Field(strict=True, gt=0, le=complaints.MAX_ID)]


def _valid_text(value: str) -> str:
    if "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError("Text contains an invalid character.")
    return value


ComplaintText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=complaints.MAX_TEXT_LENGTH),
    AfterValidator(_valid_text),
]
CommentText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=complaints.MAX_COMMENT_LENGTH),
    AfterValidator(_valid_text),
]
CSV_MEDIA_TYPES = {
    "", "text/csv", "application/csv", "text/plain", "application/vnd.ms-excel", "application/octet-stream",
}


class ComplaintFilters(BaseModel):
    q: Annotated[str, Field(max_length=complaints.MAX_TEXT_LENGTH), AfterValidator(_valid_text)] | None = None
    status: complaints.Status | None = None
    ward_id: ReferenceId | None = None
    department_id: ReferenceId | None = None
    cluster_id: ReferenceId | None = None
    repeat_only: bool = False
    date_from: Annotated[str, Field(max_length=64)] | None = None
    date_to: Annotated[str, Field(max_length=64)] | None = None
    sort: complaints.ComplaintSort = "newest"


class ComplaintPage(ComplaintFilters):
    page: Annotated[int, Field(ge=1, le=complaints.MAX_ID)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25


class JSONBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateComplaint(JSONBody):
    text: ComplaintText
    department_id: BodyId
    ward_id: BodyId


class AssignmentChange(JSONBody):
    status: complaints.Status | None = None
    assignee_id: BodyId | None = None

    @field_validator("status")
    @classmethod
    def status_cannot_be_null(cls, value):
        if value is None:
            raise ValueError("Status cannot be null.")
        return value


class UpdateComplaint(AssignmentChange):
    text: ComplaintText | None = None
    department_id: BodyId | None = None
    ward_id: BodyId | None = None

    @field_validator("text", "department_id", "ward_id")
    @classmethod
    def field_cannot_be_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null.")
        return value


class BulkUpdate(AssignmentChange):
    ids: Annotated[list[BodyId], Field(min_length=1, max_length=500)]


class CreateComment(JSONBody):
    text: CommentText


def _read_upload(file: UploadFile, limit: int) -> bytes:
    if file.size is not None and file.size > limit:
        fail(413, "payload_too_large", f"File exceeds the {limit // (1024 * 1024)} MiB limit.")
    data = file.file.read(limit + 1)
    if len(data) > limit:
        fail(413, "payload_too_large", f"File exceeds the {limit // (1024 * 1024)} MiB limit.")
    return data


def _media_type(file: UploadFile) -> str:
    return (file.content_type or "").split(";", 1)[0].strip().lower()


@router.get("")
def list_complaints(query: Annotated[ComplaintPage, Query()], actor: CurrentUser, session: Database):
    filters = query.model_dump(exclude={"page", "page_size"})
    statement = complaints.filtered_complaints(actor, **filters)
    return complaints.list_complaints(session, actor, statement, query.page, query.page_size)


@router.post("", status_code=201)
def create_complaint(body: CreateComplaint, actor: CurrentUser, session: Database):
    return complaints.create_complaint(session, actor, body.text, body.department_id, body.ward_id)


@router.post("/bulk")
def bulk_update(body: BulkUpdate, actor: StaffUser, session: Database):
    changes = body.model_dump(exclude={"ids"}, exclude_unset=True)
    if not changes:
        fail(422, "invalid_input", "Provide a status or an assignee for the bulk update.")
    return complaints.bulk_update(session, actor, set(body.ids), changes)


@router.post("/import")
def import_csv(file: Annotated[UploadFile, File()], actor: AdminUser, session: Database):
    data = _read_upload(file, complaints.MAX_CSV_BYTES)
    if not (file.filename or "").lower().endswith(".csv") or _media_type(file) not in CSV_MEDIA_TYPES:
        fail(422, "invalid_input", "Upload a CSV file.", {"file": "Use a .csv file."})
    return complaints.import_csv(session, actor, data)


@router.get("/export", response_class=Response)
def export_csv(query: Annotated[ComplaintFilters, Query()], actor: StaffUser, session: Database):
    statement = complaints.filtered_complaints(actor, **query.model_dump())
    return Response(complaints.export_csv(session, statement), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="complaints.csv"',
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/{complaint_id}")
def get_complaint(complaint_id: ComplaintId, actor: CurrentUser, session: Database):
    return complaints.complaint_detail(session, actor, complaint_id)


@router.patch("/{complaint_id}")
def update_complaint(complaint_id: ComplaintId, body: UpdateComplaint, actor: CurrentUser, session: Database):
    return complaints.update_complaint(session, actor, complaint_id, body.model_dump(exclude_unset=True))


@router.delete("/{complaint_id}", status_code=204, response_class=Response)
def delete_complaint(complaint_id: ComplaintId, actor: StaffUser, session: Database):
    complaints.delete_complaint(session, actor, complaint_id)
    return Response(status_code=204)


@router.post("/{complaint_id}/comments")
def add_comment(complaint_id: ComplaintId, body: CreateComment, actor: CurrentUser, session: Database):
    return complaints.add_comment(session, actor, complaint_id, body.text)


@router.post("/{complaint_id}/attachment")
def upload_attachment(complaint_id: ComplaintId, file: Annotated[UploadFile, File()],
                      actor: CurrentUser, session: Database):
    data = _read_upload(file, complaints.MAX_ATTACHMENT_BYTES)
    return complaints.save_attachment(session, actor, complaint_id, file.filename or "", _media_type(file), data)


@router.get("/{complaint_id}/attachment", response_class=Response)
def download_attachment(complaint_id: ComplaintId, actor: CurrentUser, session: Database):
    filename, content_type, data = complaints.load_attachment(session, actor, complaint_id)
    return Response(data, media_type=content_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
