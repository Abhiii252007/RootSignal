from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.core.config import Settings
from backend.app.core.security import hash_password
from backend.app.db import upgrade_database
from backend.app.main import create_app
from backend.app.models import Complaint, Department, Ward
from backend.seed import seed_demo

WRITE = {"X-RootSignal-Request": "1"}


def test_migrated_server_login_and_complaint_crud(tmp_path: Path):
    config = Settings(f"sqlite:///{(tmp_path / 'smoke.db').as_posix()}", "test-signing-key-" * 3, False, None)
    app = create_app(config)
    upgrade_database(app.state.engine)
    passwords = {role: f"Foundations-{role}-22!" for role in ("citizen", "officer", "admin")}
    with app.state.sessions() as session:
        seed_demo(session, hash_password, passwords)
        session.commit()
        assert session.scalar(select(func.count()).select_from(Complaint)) == 400
        seed_demo(session, hash_password, passwords)
        session.commit()
        assert session.scalar(select(func.count()).select_from(Complaint)) == 400
        ward = session.scalar(select(Ward.id).where(Ward.active.is_(True)))
        department = session.scalar(select(Department.id).where(Department.active.is_(True)))

    with TestClient(app) as officer, TestClient(app) as citizen:
        assert citizen.get("/health").json() == {"status": "ok"}
        assert citizen.get("/api/complaints").status_code == 401
        assert citizen.post("/api/auth/register", json={}).status_code == 403
        payload = {"email": "integration@example.test", "name": "Integration Citizen",
                   "password": "Integration-example-28!"}
        registration = citizen.post("/api/auth/register", json=payload, headers=WRITE)
        assert registration.status_code in (200, 201), registration.text
        assert citizen.post("/api/auth/login", json={
            "email": payload["email"], "password": payload["password"],
        }, headers=WRITE).status_code == 200
        created = citizen.post("/api/complaints", headers=WRITE, json={
            "text": "Water pressure was very low in our street this morning.",
            "ward_id": ward, "department_id": department,
        })
        assert created.status_code == 201, created.text
        path = f"/api/complaints/{created.json()['id']}"
        assert citizen.get(path).status_code == 200
        assert citizen.patch(path, headers=WRITE, json={"text": "Low pressure throughout the morning."}).status_code == 200
        assert citizen.patch(path, headers=WRITE, json={"status": "resolved"}).status_code == 403
        assert citizen.delete(path, headers=WRITE).status_code == 403
        assert citizen.get("/api/admin/users").status_code == 403
        with app.state.sessions() as session:
            from backend.app.models import User

            email = session.scalar(select(User.email).where(User.role == "officer"))
        assert officer.post("/api/auth/login", headers=WRITE,
                            json={"email": email, "password": passwords["officer"]}).status_code == 200
        updated = officer.patch(path, headers=WRITE, json={"status": "in_progress"})
        assert updated.status_code == 200, updated.text
        assert officer.post(f"{path}/comments", headers=WRITE, json={
            "text": "Inspection assigned to the water team.",
        }).status_code in (200, 201)
        assert len(officer.get(path).json()["status_history"]) >= 2
        assert officer.delete(path, headers=WRITE).status_code == 204
        assert citizen.get(path).status_code == 404
