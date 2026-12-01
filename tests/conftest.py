from contextlib import ExitStack
from dataclasses import dataclass
from functools import lru_cache
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.security import hash_password
from backend.app.db import upgrade_database
from backend.app.main import create_app
from backend.app.models import Department, User, Ward


PASSWORD = "RootSignal-QA-password-42!"
USER_FIELDS = {"id", "email", "name", "role", "active"}


def result(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def error(response, status, code=None):
    body = result(response, status)
    assert set(body) == {"error"}
    assert body["error"]["message"]
    assert body["error"]["code"]
    if code is not None:
        assert body["error"]["code"] == code
    return body["error"]


@lru_cache(maxsize=1)
def qa_password_hash():
    return hash_password(PASSWORD)


@dataclass
class Accounts:
    app: object
    clients: dict
    users: dict
    reference: dict

    def sign_in(self, name, client=None, password=PASSWORD):
        client = self.clients[name] if client is None else client
        return client.post("/api/auth/login", json={"email": self.users[name]["email"], "password": password})

    def complaint(self, name="citizen", text="Water pressure dropped along the main road."):
        return result(self.clients[name].post("/api/complaints", json=self.reference | {"text": text}), 201)


@pytest.fixture
def accounts(tmp_path):
    config = Settings(
        database_url=f"sqlite:///{(tmp_path / 'contract.sqlite3').as_posix()}",
        jwt_secret="rootsignal-contract-fixture-key-only",
        secure_cookie=False,
        allowed_origin=None,
    )
    app = create_app(config)
    upgrade_database(app.state.engine)
    run_id = uuid4().hex[:12]
    try:
        with app.state.sessions() as session:
            ward, department = Ward(name="Ward 12"), Department(name="Water")
            rows = {
                label: User(email=f"{label}-{run_id}@example.test", name=label.title(),
                            role="citizen" if label == "peer" else label,
                            password_hash=qa_password_hash())
                for label in ("citizen", "peer", "officer", "admin")
            }
            session.add_all([ward, department, *rows.values()])
            session.flush()
            users = {label: {field: getattr(row, field) for field in USER_FIELDS}
                     for label, row in rows.items()}
            reference = {"ward_id": ward.id, "department_id": department.id}
            session.commit()
        with ExitStack() as stack:
            clients = {label: stack.enter_context(TestClient(app, headers={"X-RootSignal-Request": "1"}))
                       for label in (*users, "anonymous", "second_session")}
            yield Accounts(app, clients, users, reference)
    finally:
        app.state.engine.dispose()
