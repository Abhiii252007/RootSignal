"""Analysis run lifecycle with transactional publication."""

import logging

from sqlalchemy import select, update
from sqlalchemy.orm import defer

from backend.app.db import utcnow
from backend.app.models import AnalysisRun, Complaint

from .alerts import save_alerts
from .clustering import build_groups, save_groups
from .embeddings import Embedder
from .repeats import predict_repeats, repeat_candidates, resolved_events, thresholds

LOGGER = logging.getLogger(__name__)


def enqueue_run(session, actor_id) -> AnalysisRun:
    row = AnalysisRun(actor_id=actor_id, state="running")
    session.add(row)
    session.flush()
    session.refresh(row)
    session.commit()
    return row


def _analyze(session, as_of, *, label=True):
    complaints = list(session.scalars(
        select(Complaint).options(defer(Complaint.attachment_data))
        .where(Complaint.deleted_at.is_(None))
        .order_by(Complaint.department_id, Complaint.id)
    ))
    embedder = Embedder()
    user_minimum, ward_minimum = thresholds(embedder)
    candidates = {}
    groups = []
    if complaints:
        vectors = embedder.cached(session, [complaint.text for complaint in complaints], persist=True)
        groups = build_groups(complaints, vectors)
        candidates = repeat_candidates(complaints, vectors, resolved_events(session))
    repeats = predict_repeats(candidates, user_minimum, ward_minimum)
    for complaint in complaints:
        complaint.repeat_of_id = repeats.get(complaint.id)
    published = save_groups(session, complaints, groups, embedder.tag)
    alerts = save_alerts(session, published, as_of)
    if label and published:
        from backend.app.llm.labeling import label_cluster

        for cluster, members in published:
            label_cluster(session, cluster, members)
    return {
        "complaints": len(complaints), "clusters": len(published), "repeats": len(repeats),
        "alerts": alerts, "embedding_backend": embedder.name,
        "repeat_threshold": user_minimum, "ward_repeat_threshold": ward_minimum,
    }


def execute_run(sessions, run_id):
    try:
        with sessions.begin() as session:
            # A conditional write also takes the writer lock on SQLite. A second
            # worker cannot execute the same run after it commits a final state.
            claimed = session.execute(
                update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.state == "running")
                .values(state="running")
            )
            if not claimed.rowcount:
                existing = session.get(AnalysisRun, run_id)
                return {"id": run_id, "state": existing.state if existing else "missing"}
            row = session.get(AnalysisRun, run_id)
            result = _analyze(session, utcnow().date())
            row.state = "succeeded"
            row.finished_at = utcnow()
        return {"id": run_id, "state": "succeeded", **result}
    except Exception:
        LOGGER.exception("Analysis run %s failed", run_id)
        with sessions.begin() as session:
            failed = session.execute(
                update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.state == "running")
                .values(state="failed", finished_at=utcnow(),
                        error="Analysis failed. Previous results are still available.")
            )
            if not failed.rowcount:
                existing = session.get(AnalysisRun, run_id)
                return {"id": run_id, "state": existing.state if existing else "missing"}
        return {"id": run_id, "state": "failed"}


def run_analysis(sessions):
    with sessions() as session:
        run_id = enqueue_run(session, None).id
    return execute_run(sessions, run_id)
