import asyncio
import json

import httpx2 as httpx
import pytest
from sqlalchemy import func, select

from backend.app.db import create_database, upgrade_database
from backend.app.llm import labeling
from backend.app.models import Cluster, ClusterAnalysis, Complaint, Department, User, Ward
from backend.seed import build_fixtures

ORIGINAL_REPORT, SECOND_REPORT = build_fixtures().reports[:2]


@pytest.fixture
def database(tmp_path):
    engine, sessions = create_database(f"sqlite:///{(tmp_path / 'llm.db').as_posix()}")
    upgrade_database(engine)
    try:
        yield sessions
    finally:
        engine.dispose()


def seed(session):
    ward, department = Ward(name="Ward 12"), Department(name="Water")
    citizen = User(email="synthetic@example.test", name="Synthetic resident", password_hash="unused")
    session.add_all([ward, department, citizen])
    session.flush()
    cluster = Cluster(department_id=department.id, stable_key="water", title="Water", fingerprint="first")
    session.add(cluster)
    session.flush()
    complaint = Complaint(
        id=ORIGINAL_REPORT["id"],
        citizen_id=citizen.id,
        ward_id=ward.id,
        department_id=department.id,
        cluster_id=cluster.id,
        text=ORIGINAL_REPORT["text"],
    )
    session.add(complaint)
    session.commit()
    return cluster, complaint


def result(complaint_id):
    return {
        "problem": "Low water pressure",
        "likely_root_cause": "A service interruption may explain the reported loss of supply.",
        "evidence": [{"id": complaint_id, "reason": "The report describes loss of water supply."}],
        "confidence": "low",
        "recommended_action": "Check recent pumping and outage logs.",
        "priority": "medium",
    }


def mock_provider(monkeypatch, handler):
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-key")
    sdk_client = labeling.genai.Client

    def client(**kwargs):
        options = kwargs["http_options"]
        assert options.retry_options.attempts == 1
        assert options.timeout == int(labeling.PROVIDER_TIMEOUT_SECONDS * 1000)
        options.httpx_async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return sdk_client(**kwargs)

    monkeypatch.setattr(labeling.genai, "Client", client)


def provider_message(text):
    return httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": "STOP"}],
    })


def analysis_count(session):
    return session.scalar(select(func.count()).select_from(ClusterAnalysis))


def test_no_key_skips_provider_and_cache_write(database, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def unexpected_client(**kwargs):
        pytest.fail("Provider must stay disabled without a key")

    monkeypatch.setattr(labeling.genai, "Client", unexpected_client)
    with database() as session:
        cluster, complaint = seed(session)
        assert labeling.label_cluster(session, cluster, [complaint]) is None
        assert analysis_count(session) == 0


def test_fixture_gate_retry_and_persistent_fingerprint_cache(database, monkeypatch):
    with database() as session:
        cluster, complaint = seed(session)
        cluster_id, complaint_id = cluster.id, complaint.id

    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.path.endswith("/models/configured-test-model:generateContent")
        assert request.headers["x-goog-api-key"] == "unit-test-key"
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert "evidence" in body["generationConfig"]["responseJsonSchema"]["properties"]
        samples = json.loads(body["contents"][0]["parts"][0]["text"])
        assert samples == [{"id": complaint_id, "text": ORIGINAL_REPORT["text"]}]
        return provider_message("bad JSON" if len(requests) == 1 else json.dumps(result(complaint_id)))

    mock_provider(monkeypatch, handler)
    monkeypatch.setenv("GEMINI_MODEL", "configured-test-model")
    with database() as session:
        cluster = session.get(Cluster, cluster_id)
        complaint = session.get(Complaint, complaint_id)
        edited_fixture = Complaint(id=SECOND_REPORT["id"], text="Visitor edited a fixture.")
        copied_fixture = Complaint(id=1, text=complaint.text)
        assert labeling.label_cluster(session, cluster, [edited_fixture, copied_fixture]) is None
        assert not requests
        analysis = labeling.label_cluster(session, cluster, [edited_fixture, complaint, copied_fixture])
        assert analysis.evidence == result(complaint_id)["evidence"]
        session.commit()
        analysis_id = analysis.id

    monkeypatch.delenv("GEMINI_API_KEY")
    with database() as session:
        cluster = session.get(Cluster, cluster_id)
        complaint = session.get(Complaint, complaint_id)
        assert labeling.label_cluster(session, cluster, [complaint]).id == analysis_id
        cluster.fingerprint = "materially-changed"
        assert labeling.label_cluster(session, cluster, [complaint]) is None

        monkeypatch.setenv("GEMINI_API_KEY", "unit-test-key")
        updated = labeling.label_cluster(session, cluster, [complaint])
        assert updated.id != analysis_id
        assert updated.fingerprint == "materially-changed"
        assert analysis_count(session) == 2
        session.rollback()

    with database() as session:
        assert analysis_count(session) == 1
    assert len(requests) == 3
    assert "failed validation" in requests[1]["systemInstruction"]["parts"][0]["text"]


def test_redaction_preserves_issue_and_language():
    assert labeling._redact(
        "No water. My name is Test Person. Address: 88 Test Lane. "
        "Email: test@example.test. Call +91 98765 43210. पाणी नाही."
    ) == "No water. [redacted]. [redacted]. Email: [redacted]. Call [redacted]. पाणी नाही."


@pytest.mark.parametrize("invalid_case", ["foreign_id", "string_id", "duplicate_id", "extra_field", "bad_enum"])
def test_invalid_output_retries_once_then_returns_none(database, monkeypatch, invalid_case):
    with database() as session:
        cluster, complaint = seed(session)
        bad = result(complaint.id)
        if invalid_case == "foreign_id":
            bad["evidence"][0]["id"] += 1
        elif invalid_case == "string_id":
            bad["evidence"][0]["id"] = str(complaint.id)
        elif invalid_case == "duplicate_id":
            bad["evidence"] *= 2
        elif invalid_case == "extra_field":
            bad["evidence"][0]["extra"] = "unexpected"
        else:
            bad["priority"] = "urgent"

        calls = []

        def handler(request):
            calls.append(request)
            return provider_message(json.dumps(bad))

        mock_provider(monkeypatch, handler)
        assert labeling.label_cluster(session, cluster, [complaint]) is None
        assert analysis_count(session) == 0
    assert len(calls) == 2


def test_provider_failure_returns_none_without_retry(database, monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503, json={"error": {"message": "Temporarily unavailable"}})

    mock_provider(monkeypatch, handler)
    with database() as session:
        cluster, complaint = seed(session)
        assert labeling.label_cluster(session, cluster, [complaint]) is None
        assert analysis_count(session) == 0
    assert len(calls) == 1


def test_provider_deadline_cancels_request(monkeypatch):
    cancelled = []

    class StalledClient:
        def __init__(self, **kwargs):
            self.aio = self
            self.models = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def generate_content(self, **kwargs):
            try:
                await asyncio.Future()
            finally:
                cancelled.append(True)

    monkeypatch.setattr(labeling.genai, "Client", StalledClient)
    monkeypatch.setattr(labeling, "PROVIDER_TIMEOUT_SECONDS", 0.05)
    assert asyncio.run(labeling._request_analysis("unit-test-key", "test-model", {1: "Synthetic"})) is None
    assert cancelled == [True]
