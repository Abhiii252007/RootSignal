"""Similarity floor for cluster routing and ranked historical examples."""

import os
from collections import defaultdict

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import defer

from backend.app.models import Cluster, Complaint

from .clustering import fingerprint
from .embeddings import FALLBACK, Embedder, normalize_text, units


def threshold(embedder) -> float:
    default = "0.30" if embedder.name == FALLBACK else "0.48"
    value = float(os.getenv("ROOTSIGNAL_MATCH_THRESHOLD", default))
    if not 0 <= value <= 1:
        raise ValueError("ROOTSIGNAL_MATCH_THRESHOLD must be between zero and one")
    return value


def match_complaint(session, text, ward_id=None, department_id=None):
    if not normalize_text(text):
        return None, []
    clusters_query = select(Cluster).where(Cluster.active).order_by(Cluster.id)
    if department_id is not None:
        clusters_query = clusters_query.where(Cluster.department_id == department_id)
    clusters = {cluster.id: cluster for cluster in session.scalars(clusters_query)}
    if not clusters:
        return None, []

    query = (
        select(Complaint)
        .join(Cluster, Cluster.id == Complaint.cluster_id)
        .options(defer(Complaint.attachment_data))
        .where(Complaint.deleted_at.is_(None), Complaint.department_id == Cluster.department_id,
               Cluster.active)
        .order_by(Complaint.id)
    )
    if ward_id is not None:
        query = query.where(Complaint.ward_id == ward_id)
    if department_id is not None:
        query = query.where(Complaint.department_id == department_id)
    members = defaultdict(list)
    for complaint in session.scalars(query):
        if complaint.cluster_id in clusters:
            members[complaint.cluster_id].append(complaint)
    if not members:
        return None, []

    embedder = Embedder()
    vector = embedder.encode([text])[0]
    minimum = threshold(embedder)
    winner = None
    best = minimum
    by_cluster_vectors = {}
    for cluster_id, rows in members.items():
        cluster = clusters[cluster_id]
        if (
            ward_id is None and cluster.fingerprint == fingerprint(rows, embedder.tag)
            and len(cluster.centroid) == len(vector)
        ):
            centroid = cluster.centroid
        else:
            matrix = embedder.cached(session, [row.text for row in rows])
            by_cluster_vectors[cluster_id] = matrix
            centroid = units([matrix.mean(axis=0)])[0]
        score = float(vector @ centroid)
        if score >= minimum and (winner is None or score > best):
            winner, best = cluster, score
    if winner is None:
        return None, []

    rows = members[winner.id]
    matrix = by_cluster_vectors.get(winner.id)
    if matrix is None:
        matrix = embedder.cached(session, [row.text for row in rows])
    ranked = sorted(zip(np.einsum("ij,j->i", matrix, vector), rows), key=lambda pair: (-pair[0], pair[1].id))
    return winner, [row for score, row in ranked if score >= minimum]
