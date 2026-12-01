import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from backend.app.core.http import audit, fail, get_session
from backend.app.core.security import admin_user, current_user, staff_user
from backend.app.db import utcnow
from backend.app.models import (
    Alert, AnalysisRun, Cluster, ClusterAnalysis, ClusterFeedback, Complaint,
    ComplaintStatusHistory, Department, Ward,
)

router = APIRouter(prefix="/api/intelligence")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FeedbackInput(Input):
    decision: Literal["confirm", "reject"]
    note: str | None = Field(default=None, max_length=1200)


class AlertInput(Input):
    state: Literal["acknowledged", "dismissed"]


class CheckInput(Input):
    text: str = Field(min_length=10, max_length=4000)
    ward_id: int | None = Field(default=None, gt=0)
    department_id: int | None = Field(default=None, gt=0)


def stamp(value):
    return value.isoformat() + "Z" if value else None


def week_of(value):
    return (value.date() - timedelta(days=value.weekday())).isoformat()


def weekly(rows):
    counts = Counter(week_of(row.created_at) for row in rows)
    return [{"week": week, "count": count} for week, count in sorted(counts.items())]


def eligible(session):
    statement = select(Complaint).options(defer(Complaint.attachment_data))
    return list(session.scalars(statement.where(Complaint.deleted_at.is_(None)).order_by(Complaint.id)))


def rows_for_cluster(session, cluster):
    statement = select(Complaint).options(defer(Complaint.attachment_data))
    return list(session.scalars(statement.where(
        Complaint.deleted_at.is_(None), Complaint.cluster_id == cluster.id
    ).order_by(Complaint.created_at.desc(), Complaint.id.desc())))


def active_cluster(session, cluster_id):
    cluster = session.get(Cluster, cluster_id)
    if not cluster or not cluster.active:
        fail(404, "not_found", "Cluster not found.")
    return cluster


def closure_counts(session, rows, all_repeats):
    ids = {row.id for row in rows}
    resolved = set(session.scalars(select(ComplaintStatusHistory.complaint_id).join(Complaint).where(
        Complaint.deleted_at.is_(None), ComplaintStatusHistory.status == "resolved",
    ).distinct())) & ids
    resolved.update(row.id for row in rows if row.resolved_at is not None or row.status == "resolved")
    ineffective = resolved & all_repeats
    score = 1 - len(ineffective) / len(resolved) if resolved else None
    return len(resolved), len(ineffective), score


def compact_complaint(row, include_text=True):
    result = {
        "id": row.id, "status": row.status, "ward_id": row.ward_id, "department_id": row.department_id,
        "created_at": stamp(row.created_at), "resolved_at": stamp(row.resolved_at), "repeat_of_id": row.repeat_of_id,
    }
    if include_text:
        result["text"] = row.text
    return result


def cached_analysis(session, cluster):
    return session.scalar(select(ClusterAnalysis).where(
        ClusterAnalysis.cluster_id == cluster.id, ClusterAnalysis.fingerprint == cluster.fingerprint,
    ))


def cluster_item(session, cluster, rows, ward_names, current_week, citizen=False):
    wards = Counter(row.ward_id for row in rows)
    monday = current_week - timedelta(days=current_week.weekday())
    latest = (monday - timedelta(days=7)).isoformat()
    previous = (monday - timedelta(days=14)).isoformat()
    counts = Counter(week_of(row.created_at) for row in rows)
    trend = counts[latest] - counts[previous]
    repeats = sum(row.repeat_of_id is not None for row in rows)
    repeat_rate = repeats / len(rows) if rows else 0
    growth = min(max(trend, 0) / max(counts[previous], 1), 1)
    priority = round(100 * min(len(rows) / 40, 1) * repeat_rate * growth)
    analysis = cached_analysis(session, cluster)
    visible_ids = {row.id for row in rows}
    return {
        "id": cluster.id, "title": analysis.problem if analysis else cluster.title,
        "department_id": cluster.department_id, "size": len(rows),
        "wards": [{"id": ward, "name": ward_names[ward], "count": count} for ward, count in wards.most_common()],
        "trend": trend, "repeat_rate": repeat_rate, "priority_score": priority,
        "keywords": [] if citizen else cluster.keywords,
        "analysis": {
            "problem": analysis.problem, "likely_root_cause": analysis.likely_root_cause,
            "evidence": [] if citizen else [entry for entry in analysis.evidence if entry.get("id") in visible_ids],
            "confidence": analysis.confidence, "recommended_action": analysis.recommended_action,
            "priority": analysis.priority, "created_at": stamp(analysis.created_at),
        } if analysis else None,
    }


@router.get("/overview")
def overview(session=Depends(get_session), actor=Depends(staff_user)):
    rows = eligible(session)
    clusters = list(session.scalars(select(Cluster.id).where(Cluster.active.is_(True))))
    repeat = [row for row in rows if row.repeat_of_id is not None]
    _, _, score = closure_counts(session, rows, {row.repeat_of_id for row in repeat})
    used_clusters = {row.cluster_id for row in rows}
    return {
        "total_complaints": len(rows), "cluster_count": len(used_clusters.intersection(clusters)),
        "repeat_count": len(repeat), "repeat_rate": len(repeat) / len(rows) if rows else None,
        "closure_quality": score, "weekly": weekly(rows),
    }


@router.get("/clusters")
def clusters(session=Depends(get_session), actor=Depends(staff_user)):
    rows = eligible(session)
    collections = defaultdict(list)
    for row in rows:
        if row.cluster_id:
            collections[row.cluster_id].append(row)
    wards = dict(session.execute(select(Ward.id, Ward.name)).all())
    anchor = utcnow().date()
    items = [cluster_item(session, cluster, collections[cluster.id], wards, anchor)
             for cluster in session.scalars(select(Cluster).where(Cluster.active.is_(True)))
             if collections[cluster.id]]
    return {"items": sorted(items, key=lambda item: (-item["size"], item["id"]))}


def feedback_item(row):
    return {"id": row.id, "analysis_id": row.analysis_id, "officer_id": row.officer_id,
            "decision": row.decision, "note": row.note, "created_at": stamp(row.created_at)}


@router.get("/clusters/{cluster_id}")
def cluster_detail(cluster_id: int, session=Depends(get_session), actor=Depends(staff_user)):
    cluster = active_cluster(session, cluster_id)
    rows = rows_for_cluster(session, cluster)
    wards = dict(session.execute(select(Ward.id, Ward.name)).all())
    feedback = session.scalars(select(ClusterFeedback).where(
        ClusterFeedback.cluster_id == cluster.id
    ).order_by(ClusterFeedback.created_at.desc(), ClusterFeedback.id.desc()))
    return cluster_item(session, cluster, rows, wards, utcnow().date()) | {
        "members": [compact_complaint(row) for row in rows], "weekly": weekly(rows),
        "feedback": [feedback_item(row) for row in feedback],
    }


@router.post("/clusters/{cluster_id}/feedback", status_code=201)
def cluster_feedback(cluster_id: int, body: FeedbackInput, session=Depends(get_session), actor=Depends(staff_user)):
    cluster = active_cluster(session, cluster_id)
    analysis = cached_analysis(session, cluster)
    if analysis is None:
        fail(409, "analysis_unavailable", "A root-cause hypothesis must be available before it can be reviewed.")
    row = ClusterFeedback(cluster_id=cluster.id, analysis_id=analysis.id, officer_id=actor.id,
                          decision=body.decision, note=body.note)
    session.add(row)
    audit(session, actor, "cluster.reviewed", "cluster", cluster.id, {"decision": body.decision})
    session.commit()
    return feedback_item(row)


@router.get("/repeats")
def repeats(session=Depends(get_session), actor=Depends(staff_user)):
    rows = eligible(session)
    by_id = {row.id: row for row in rows}
    repeated = [row for row in rows if row.repeat_of_id in by_id]
    previous_ids = {row.repeat_of_id for row in repeated}
    resolved_ids = set(session.scalars(select(ComplaintStatusHistory.complaint_id).join(Complaint).where(
        ComplaintStatusHistory.status == "resolved", Complaint.deleted_at.is_(None)
    ).distinct()))
    resolved_ids.update(row.id for row in rows if row.resolved_at is not None or row.status == "resolved")
    quality = []
    for kind, model, field in (("department", Department, "department_id"), ("ward", Ward, "ward_id")):
        total = Counter(getattr(by_id[row_id], field) for row_id in resolved_ids)
        ineffective = Counter(getattr(by_id[row_id], field) for row_id in resolved_ids & previous_ids)
        for ref in session.scalars(select(model).order_by(model.name)):
            count = total[ref.id]
            bad = ineffective[ref.id]
            quality.append({"kind": kind, "id": ref.id, "name": ref.name, "resolved": count,
                            "ineffective": bad, "score": 1 - bad / count if count else None})
    return {"items": [compact_complaint(row) for row in reversed(repeated)], "quality": quality}


def alert_item(row, cluster, analysis):
    return {
        "id": row.id, "cluster_id": row.cluster_id, "title": cluster.title, "week": row.week,
        "current_count": row.current_count, "baseline_count": row.baseline_count, "state": row.state,
        "recommended_action": analysis.recommended_action if analysis else "Review recent reports and verify the recurring service issue with the department.",
        "action_source": "hypothesis" if analysis else "review",
    }


@router.get("/alerts")
def alerts(session=Depends(get_session), actor=Depends(staff_user)):
    rows = session.execute(select(Alert, Cluster).join(Cluster).where(
        Cluster.active.is_(True)
    ).order_by(Alert.week.desc(), Alert.id.desc()))
    return {"items": [alert_item(row, cluster, cached_analysis(session, cluster)) for row, cluster in rows]}


@router.patch("/alerts/{alert_id}")
def update_alert(alert_id: int, body: AlertInput, session=Depends(get_session), actor=Depends(staff_user)):
    row = session.get(Alert, alert_id, with_for_update=True)
    if not row:
        fail(404, "not_found", "Alert not found.")
    cluster = active_cluster(session, row.cluster_id)
    if row.state != body.state:
        row.state, row.actor_id = body.state, actor.id
        audit(session, actor, f"alert.{body.state}", "alert", row.id)
        session.commit()
    return alert_item(row, cluster, cached_analysis(session, cluster))


@router.get("/heatmap")
def heatmap(session=Depends(get_session), actor=Depends(staff_user)):
    counts = Counter((row.ward_id, week_of(row.created_at)) for row in eligible(session))
    return {
        "wards": [{"id": row.id, "name": row.name} for row in session.scalars(select(Ward).order_by(Ward.name))],
        "weeks": sorted({week for _, week in counts}),
        "cells": [{"ward_id": ward, "week": week, "count": count} for (ward, week), count in sorted(counts.items())],
    }


@router.post("/check")
def check(body: CheckInput, session=Depends(get_session), actor=Depends(current_user)):
    from backend.app.ml.matcher import match_complaint

    fields = {}
    for name, model in (("ward_id", Ward), ("department_id", Department)):
        value = getattr(body, name)
        if value is not None and session.get(model, value) is None:
            fields[name] = "Select an existing option."
    if fields:
        fail(422, "invalid_input", "Check the indicated fields.", fields)
    ward_id = body.ward_id
    if ward_id is None:
        mentioned = {int(number) for number in re.findall(r"\bward\s+([0-9]{1,5})\b", body.text, re.I)}
        if len(mentioned) == 1:
            ward_id = session.scalar(select(Ward.id).where(
                Ward.active.is_(True), func.lower(Ward.name) == f"ward {mentioned.pop()}",
            ).order_by(Ward.id))
    cluster, matches = match_complaint(session, body.text, ward_id, body.department_id)
    if cluster is None:
        return {"cluster": None, "similar_count": 0, "tickets": []}
    rows = rows_for_cluster(session, cluster)
    wards = dict(session.execute(select(Ward.id, Ward.name)).all())
    citizen = actor.role == "citizen"
    visible = []
    for ticket in matches[:3]:
        item = {"status": ticket.status, "ward_id": ticket.ward_id}
        if not citizen or ticket.citizen_id == actor.id:
            item |= {"id": ticket.id, "text": ticket.text}
        visible.append(item)
    return {
        "cluster": cluster_item(session, cluster, rows, wards, utcnow().date(), citizen=citizen),
        "similar_count": len(matches), "tickets": visible,
    }


def run_item(row):
    return {"id": row.id, "state": row.state, "created_at": stamp(row.created_at),
            "finished_at": stamp(row.finished_at), "error": row.error}


@router.post("/runs", status_code=202)
def start_run(request: Request, tasks: BackgroundTasks, session=Depends(get_session), actor=Depends(admin_user)):
    from backend.app.ml.pipeline import enqueue_run, execute_run

    try:
        row = enqueue_run(session, actor.id)
    except IntegrityError:
        session.rollback()
        fail(409, "analysis_running", "Analysis is already running.")
    tasks.add_task(execute_run, request.app.state.sessions, row.id)
    return {"id": row.id, "state": row.state}


@router.get("/runs/{run_id}")
def get_run(run_id: int, session=Depends(get_session), actor=Depends(admin_user)):
    row = session.get(AnalysisRun, run_id)
    if row is None:
        fail(404, "not_found", "Analysis run not found.")
    return run_item(row)
