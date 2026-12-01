import pytest

from backend.app.models import Alert, Cluster, ClusterAnalysis, Complaint
from conftest import error, result


INTELLIGENCE = "/api/intelligence"
SAMPLE = "Water supply stopped at the valve on Market Street."


@pytest.fixture(autouse=True)
def deterministic_embeddings(monkeypatch):
    monkeypatch.setenv("ROOTSIGNAL_EMBEDDING_MODE", "hash")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def test_staff_access_empty_metrics_and_analysis_run(accounts):
    citizen, officer, admin = (accounts.clients[role] for role in ("citizen", "officer", "admin"))
    for role in ("citizen", "officer", "admin"):
        result(accounts.sign_in(role))
    for route in ("overview", "clusters", "repeats", "alerts", "heatmap"):
        error(citizen.get(f"{INTELLIGENCE}/{route}"), 403)
    assert result(officer.get(f"{INTELLIGENCE}/overview")) == {
        "total_complaints": 0, "cluster_count": 0, "repeat_count": 0,
        "repeat_rate": None, "closure_quality": None, "weekly": [],
    }
    assert result(officer.get(f"{INTELLIGENCE}/clusters")) == {"items": []}
    assert result(officer.get(f"{INTELLIGENCE}/alerts")) == {"items": []}
    assert result(officer.get(f"{INTELLIGENCE}/heatmap"))["cells"] == []
    check = f"{INTELLIGENCE}/check"
    error(accounts.clients["anonymous"].post(check, json={"text": SAMPLE}), 401)
    error(citizen.post(check, json={"text": "short"}), 422)
    error(citizen.post(check, json={"text": SAMPLE, "ward_id": 999999}), 422)
    assert result(citizen.post(check, json={"text": SAMPLE})) == {
        "cluster": None, "similar_count": 0, "tickets": [],
    }
    runs = f"{INTELLIGENCE}/runs"
    error(officer.post(runs), 403)
    error(admin.get(f"{runs}/999999"), 404)
    tickets = {accounts.complaint(text=text)["id"] for text in (SAMPLE, f"{SAMPLE} The issue continues.")}
    run = result(admin.post(runs), 202)
    assert run["state"] == "running"
    error(officer.get(f"{runs}/{run['id']}"), 403)
    finished = result(admin.get(f"{runs}/{run['id']}"))
    assert finished["state"] == "succeeded", finished
    assert finished["finished_at"] and finished["error"] is None
    clusters = result(officer.get(f"{INTELLIGENCE}/clusters"))["items"]
    assert len(clusters) == 1 and clusters[0]["size"] == 2
    cluster = result(officer.get(f"{INTELLIGENCE}/clusters/{clusters[0]['id']}"))
    assert {row["id"] for row in cluster["members"]} == tickets


def test_persisted_intelligence_rollups_feedback_alerts_and_match(accounts):
    citizen, officer = (accounts.clients[role] for role in ("citizen", "officer"))
    for role in ("citizen", "peer", "officer"):
        result(accounts.sign_in(role))
    earlier = accounts.complaint("peer", SAMPLE)["id"]
    first_repeat = accounts.complaint("citizen", f"{SAMPLE} Supply remains unavailable.")["id"]
    second_repeat = accounts.complaint("peer", f"{SAMPLE} The north side lost supply.")["id"]
    removed = accounts.complaint("citizen", "A deleted sample that must not appear.")["id"]
    assert officer.delete(f"/api/complaints/{removed}").status_code == 204
    result(officer.patch(f"/api/complaints/{earlier}", json={"status": "resolved"}))
    result(officer.patch(f"/api/complaints/{earlier}", json={"status": "reopened"}))

    # Seed published results to exercise the read contracts independently of clustering.
    with accounts.app.state.sessions.begin() as session:
        cluster = Cluster(stable_key="qa-market-valve", department_id=accounts.reference["department_id"],
                          title="Market Street water supply", fingerprint="qa-fingerprint", keywords=["water", "valve"])
        session.add(cluster)
        session.flush()
        cluster_id = cluster.id
        for identifier in (earlier, first_repeat, second_repeat, removed):
            session.get(Complaint, identifier).cluster_id = cluster_id
        for identifier in (first_repeat, second_repeat):
            session.get(Complaint, identifier).repeat_of_id = earlier
        alert = Alert(cluster_id=cluster_id, week="2026-11-23", current_count=9, baseline_count=2)
        session.add(alert)
        session.flush()
        alert_id = alert.id

    overview = result(officer.get(f"{INTELLIGENCE}/overview"))
    assert (overview["total_complaints"], overview["cluster_count"], overview["repeat_count"]) == (3, 1, 2)
    assert (overview["repeat_rate"], overview["closure_quality"]) == (2 / 3, 0)
    assert sum(week["count"] for week in overview["weekly"]) == 3
    heatmap = result(officer.get(f"{INTELLIGENCE}/heatmap"))
    assert sum(cell["count"] for cell in heatmap["cells"]) == 3
    repeats = result(officer.get(f"{INTELLIGENCE}/repeats"))
    assert {(item["id"], item["repeat_of_id"]) for item in repeats["items"]} == {
        (first_repeat, earlier), (second_repeat, earlier),
    }
    assert {row["kind"] for row in repeats["quality"]} == {"ward", "department"}
    assert all((row["resolved"], row["ineffective"], row["score"]) == (1, 1, 0) for row in repeats["quality"])
    clusters = result(officer.get(f"{INTELLIGENCE}/clusters"))["items"]
    assert [(item["id"], item["size"], item["analysis"]) for item in clusters] == [(cluster_id, 3, None)]
    cluster_path = f"{INTELLIGENCE}/clusters/{cluster_id}"
    assert {row["id"] for row in result(officer.get(cluster_path))["members"]} == {earlier, first_repeat, second_repeat}
    error(officer.post(f"{cluster_path}/feedback", json={"decision": "confirm"}), 409, "analysis_unavailable")
    error(citizen.get(cluster_path), 403)
    with accounts.app.state.sessions.begin() as session:
        session.add(ClusterAnalysis(
            cluster_id=cluster_id, fingerprint="qa-fingerprint", problem="Market Street water outage",
            likely_root_cause="Valve obstruction", evidence=[{"id": earlier, "reason": "Valve mentioned"}],
            confidence="medium", recommended_action="Inspect the valve", priority="medium",
        ))
    feedback = f"{cluster_path}/feedback"
    error(citizen.post(feedback, json={"decision": "confirm"}), 403)
    error(officer.post(feedback, json={"decision": "unknown"}), 422)
    saved = result(officer.post(feedback, json={"decision": "confirm", "note": "Valve inspected."}), 201)
    assert result(officer.get(cluster_path))["feedback"] == [saved]
    alerts = f"{INTELLIGENCE}/alerts"
    alert_path = f"{alerts}/{alert_id}"
    assert result(officer.get(alerts))["items"][0]["state"] == "open"
    error(citizen.patch(alert_path, json={"state": "acknowledged"}), 403)
    error(officer.patch(alert_path, json={"state": "open"}), 422)
    assert result(officer.patch(alert_path, json={"state": "acknowledged"}))["state"] == "acknowledged"
    assert result(officer.get(alerts))["items"][0]["state"] == "acknowledged"

    check = f"{INTELLIGENCE}/check"
    query = accounts.reference | {"text": SAMPLE}
    match = result(officer.post(check, json=query))
    assert match["cluster"]["id"] == cluster_id
    assert match["cluster"]["analysis"]["evidence"][0]["id"] == earlier
    assert {row["id"] for row in match["tickets"]} == {earlier, first_repeat, second_repeat}
    citizen_match = result(citizen.post(check, json=query))
    assert citizen_match["cluster"]["id"] == cluster_id
    assert citizen_match["similar_count"] == 3
    assert not (citizen_match["cluster"]["analysis"] or {}).get("evidence")
    assert {row["id"] for row in citizen_match["tickets"] if "id" in row} <= {first_repeat}
    assert SAMPLE not in {row.get("text") for row in citizen_match["tickets"]}
    assert sum("id" not in row and "text" not in row for row in citizen_match["tickets"]) >= 2

