"""Serve the actual application with a disposable SQLite database."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend.app import main
from backend.app.core.config import Settings
from backend.app.core.security import hash_password
from backend.app.db import upgrade_database
from backend.app.models import Cluster, ClusterAnalysis, Complaint, Department, User, Ward


def serve():
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["ROOTSIGNAL_EMBEDDING_MODE"] = "hash"
    with TemporaryDirectory(prefix="rootsignal-browser-") as directory:
        database = Path(directory) / "qa.sqlite3"
        settings = Settings(f"sqlite:///{database.as_posix()}", "local-e2e-key-never-used-outside-tests", False, None)
        if dist := os.environ.get("ROOTSIGNAL_E2E_DIST"):
            main.DIST = Path(dist).resolve()
        app = main.create_app(settings)
        upgrade_database(app.state.engine)
        try:
            with app.state.sessions.begin() as session:
                ward = Ward(name="Ward 5")
                department = Department(name="Water")
                session.add_all([ward, department])
                officer = User(email="officer-e2e@example.test", name="QA Officer", role="officer",
                               password_hash=hash_password("Local-E2E-Officer-42!"))
                session.add(officer)
                session.flush()
                cluster = Cluster(department_id=department.id, stable_key="e2e-water",
                                  fingerprint="e2e-analysis", title="Ward 5 water outage")
                session.add(cluster)
                session.flush()
                report = Complaint(citizen_id=officer.id, department_id=department.id, ward_id=ward.id,
                                   cluster_id=cluster.id, text="No water supply around the Ward 5 station.")
                session.add(report)
                session.flush()
                session.add(ClusterAnalysis(
                    cluster_id=cluster.id, fingerprint=cluster.fingerprint, problem=cluster.title,
                    likely_root_cause="A pump fault may explain the outage.",
                    evidence=[{"id": report.id, "reason": "The report identifies the affected water service."}],
                    confidence="medium", recommended_action="Inspect the water station pump.", priority="medium",
                ))
            uvicorn.run(app, host="127.0.0.1", port=int(os.environ["ROOTSIGNAL_E2E_PORT"]), access_log=False)
        finally:
            app.state.engine.dispose()


if __name__ == "__main__":
    serve()
