import base64
import csv
import io

import pytest

from conftest import error, result


QUEUE = "/api/complaints"
PHOTO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aNVsAAAAASUVORK5CYII="
)


@pytest.fixture
def queue(accounts):
    for role in ("citizen", "peer", "officer", "admin"):
        result(accounts.sign_in(role))
    return accounts


def test_queue_scope_filters_and_pagination(queue):
    citizen, peer, officer = (queue.clients[role] for role in ("citizen", "peer", "officer"))
    first = queue.complaint(text="Ward 12 low water pressure at the school.")
    second = queue.complaint(text="Ward 12 missed waste pickup.")
    other = queue.complaint("peer", "Ward 12 low water pressure at the market.")
    page = result(citizen.get(QUEUE, params={"sort": "oldest", "page_size": 1}))
    assert (page["total"], page["page"], page["page_size"]) == (2, 1, 1)
    assert [item["id"] for item in page["items"]] == [first["id"]]
    assert result(citizen.get(QUEUE, params={"page": 2, "page_size": 1, "sort": "oldest"}))["items"][0]["id"] == second["id"]
    assert result(peer.get(QUEUE))["total"] == 1
    assert error(citizen.get(f"{QUEUE}/{other['id']}"), 404, "not_found")
    day = first["created_at"][:10]
    filtered = result(officer.get(QUEUE, params=queue.reference | {
        "q": "water pressure", "status": "open", "date_from": day, "date_to": day,
    }))
    assert {item["id"] for item in filtered["items"]} == {first["id"], other["id"]}
    for params in ({"page": 0}, {"status": "done"}, {"date_from": "yesterday"},
                   {"date_from": "2026-11-30", "date_to": "2026-11-29"}):
        error(citizen.get(QUEUE, params=params), 422, "invalid_input")
    error(citizen.post(QUEUE, json=queue.reference | {"text": "  "}), 422)
    assert error(citizen.post(QUEUE, json=queue.reference | {"text": "Leak", "ward_id": 999999}), 422)["fields"]["ward_id"]


def test_owner_staff_comments_and_lifecycle(queue):
    citizen, peer, officer = (queue.clients[role] for role in ("citizen", "peer", "officer"))
    initial = queue.complaint()
    path = f"{QUEUE}/{initial['id']}"
    assert initial["status"] == "open" and initial["resolved_at"] is None
    error(peer.patch(path, json={"text": "An unrelated update."}), 404, "not_found")
    error(peer.post(f"{path}/comments", json={"text": "Peer comment"}), 404, "not_found")
    assert result(citizen.patch(path, json={"text": "Water pressure dropped again."}))["text"] == "Water pressure dropped again."
    for change in ({"status": "resolved"}, {"assignee_id": queue.users["officer"]["id"]}):
        error(citizen.patch(path, json=change), 403)
    error(citizen.delete(path), 403)
    error(officer.patch(path, json={"assignee_id": queue.users["citizen"]["id"]}), 422)
    resolved = result(officer.patch(path, json={"status": "resolved", "assignee_id": queue.users["officer"]["id"]}))
    assert resolved["resolved_at"] and resolved["assignee_id"] == queue.users["officer"]["id"]
    error(citizen.patch(path, json={"text": "Water pressure update."}), 403)
    error(officer.post(f"{path}/comments", json={"text": "  "}), 422)
    for client, note in ((officer, "Water valve inspected."), (citizen, "Pressure is back.")):
        added = client.post(f"{path}/comments", json={"text": note})
        assert added.status_code in (200, 201), added.text
        assert added.json()["text"] == note
    reopened = result(officer.patch(path, json={"status": "reopened", "assignee_id": None}))
    assert reopened["resolved_at"] is None and reopened["assignee_id"] is None
    detail = result(citizen.get(path))
    assert {(item["text"], item["author_id"]) for item in detail["comments"]} == {
        ("Water valve inspected.", queue.users["officer"]["id"]),
        ("Pressure is back.", queue.users["citizen"]["id"]),
    }
    assert [(item["previous_status"], item["status"]) for item in detail["status_history"]] == [
        (None, "open"), ("open", "resolved"), ("resolved", "reopened"),
    ]
    assert [item["actor_name"] for item in detail["status_history"]] == [
        queue.users[role]["name"] for role in ("citizen", "officer", "officer")
    ]
    assert officer.delete(path).status_code == 204
    error(officer.get(path), 404)
    assert result(citizen.get(QUEUE))["total"] == 0


def test_bulk_updates_are_atomic(queue):
    citizen, officer = (queue.clients[role] for role in ("citizen", "officer"))
    ids = [queue.complaint()["id"], queue.complaint("peer")["id"]]
    path = f"{QUEUE}/bulk"
    request = {"ids": ids, "status": "in_progress", "assignee_id": queue.users["officer"]["id"]}
    error(citizen.post(path, json=request), 403)
    error(officer.post(path, json={"ids": ids}), 422)
    error(officer.post(path, json=request | {"ids": [ids[0], 999999]}), 404)
    error(officer.post(path, json=request | {"assignee_id": queue.users["citizen"]["id"]}), 422)
    for identifier in ids:
        unchanged = result(officer.get(f"{QUEUE}/{identifier}"))
        assert unchanged["status"] == "open" and unchanged["assignee_id"] is None
        assert len(unchanged["status_history"]) == 1
    assert result(officer.post(path, json=request | {"ids": [*ids, ids[0]]})) == {"updated": 2}
    assert result(officer.post(path, json=request)) == {"updated": 0}
    for identifier in ids:
        updated = result(officer.get(f"{QUEUE}/{identifier}"))
        assert updated["status"] == "in_progress" and updated["assignee_id"] == request["assignee_id"]
        assert len(updated["status_history"]) == 2


def test_csv_partial_import_filtered_export_and_access(queue):
    admin, officer, citizen = (queue.clients[role] for role in ("admin", "officer", "citizen"))
    email = queue.users["citizen"]["email"]
    contents = io.StringIO(newline="")
    csv.writer(contents).writerows([
        ["text", "ward", "department", "email", "date", "status", "resolved_date"],
        ["Baseline report, with a comma", "Ward 12", "Water", email, "2026-11-01", "resolved", "2026-11-02"],
        ["Invalid ward", "Ward missing", "Water", email, "", "", ""],
        ["+Water pressure follow-up", "Ward 12", "Water", email, "2026-11-03", "", ""],
    ])
    upload = {"file": ("complaints.csv", contents.getvalue().encode("utf-8-sig"), "text/csv")}
    error(officer.post(f"{QUEUE}/import", files=upload), 403)
    error(citizen.get(f"{QUEUE}/export"), 403)
    error(admin.post(f"{QUEUE}/import", files={"file": ("invalid.csv", b"text,ward\nonly,two", "text/csv")}), 422)
    imported = result(admin.post(f"{QUEUE}/import", files=upload))
    assert imported["imported"] == 2
    assert [item["row"] for item in imported["errors"]] == [3]
    tickets = result(citizen.get(QUEUE))["items"]
    assert {ticket["text"] for ticket in tickets} == {"Baseline report, with a comma", "+Water pressure follow-up"}
    resolved = next(ticket for ticket in tickets if ticket["status"] == "resolved")
    assert resolved["resolved_at"].startswith("2026-11-02")
    shipped = officer.get(f"{QUEUE}/export", params={"status": "open", "ward_id": queue.reference["ward_id"]})
    assert shipped.status_code == 200
    assert shipped.headers["content-type"].startswith("text/csv")
    assert "attachment" in shipped.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(shipped.content.decode("utf-8-sig"))))
    assert [row["text"] for row in rows] == ["'+Water pressure follow-up"]


def test_attachment_round_trip_scope_constraints_and_soft_delete(queue):
    citizen, peer, officer = (queue.clients[role] for role in ("citizen", "peer", "officer"))
    path = f"{QUEUE}/{queue.complaint()['id']}"
    route = f"{path}/attachment"
    upload = {"file": ("valve-photo.png", PHOTO, "image/png")}
    error(citizen.get(route), 404)
    error(peer.post(route, files=upload), 404)
    error(citizen.post(route, files={"file": ("notes.txt", b"Water outage", "text/plain")}), 422)
    error(citizen.post(route, files={"file": ("oversized.png", PHOTO.ljust(2 * 1024**2 + 1, b"0"), "image/png")}), 413)
    assert result(citizen.post(route, files=upload))["attachment_name"] == "valve-photo.png"
    for permitted in (citizen, officer):
        download = permitted.get(route)
        assert download.status_code == 200 and download.content == PHOTO
        assert download.headers["content-type"] == "image/png"
        assert "valve-photo.png" in download.headers["content-disposition"]
    error(peer.get(route), 404)
    result(officer.patch(path, json={"status": "resolved"}))
    error(citizen.post(route, files=upload), 403)
    assert citizen.get(route).status_code == 200
    assert officer.delete(path).status_code == 204
    error(officer.get(route), 404)
