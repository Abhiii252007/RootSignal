"""Department-local clustering and stable, one-to-one identity reconciliation."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import os
from uuid import uuid4

import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sqlalchemy import select
from threadpoolctl import threadpool_limits

from backend.app.db import utcnow
from backend.app.models import Cluster

from .embeddings import digest, normalize_text, tokens, units


@dataclass
class Group:
    members: list
    centroid: np.ndarray

    @property
    def ids(self) -> set[int]:
        return {member.id for member in self.members}


def build_groups(complaints, vectors) -> list[Group]:
    by_department = defaultdict(list)
    for index, complaint in enumerate(complaints):
        by_department[complaint.department_id].append(index)

    groups = []
    maximum = max(1, int(os.getenv("ROOTSIGNAL_MAX_CLUSTERS_PER_DEPARTMENT", "8")))
    with threadpool_limits(limits=1):
        for indices in by_department.values():
            matrix = vectors[indices]
            best = np.zeros(len(indices), dtype=int)
            best_score = 0.10
            # Minimum support and a complexity penalty limit fragmentation.
            limit = min(maximum, len(indices) // 5, len(np.unique(matrix, axis=0)))
            for count in range(2, limit + 1):
                predicted = KMeans(n_clusters=count, n_init=10, random_state=42).fit_predict(matrix)
                if np.min(np.bincount(predicted, minlength=count)) < 3:
                    continue
                if len(matrix) > 600:
                    sample = np.random.default_rng(42).choice(len(matrix), 600, replace=False)
                    sampled_labels = predicted[sample]
                    if len(np.unique(sampled_labels)) < 2:
                        continue
                    score = silhouette_score(matrix[sample], sampled_labels, metric="cosine")
                else:
                    score = silhouette_score(matrix, predicted, metric="cosine")
                score -= 0.10 * (count - 1)
                if score > best_score:
                    best, best_score = predicted, score
            for label in np.unique(best):
                selected = np.flatnonzero(best == label)
                members = [complaints[indices[index]] for index in selected]
                centroid = units([matrix[selected].mean(axis=0)])[0]
                groups.append(Group(members, centroid))
    return groups


_STOP = set(
    "the is was are in at to of and on have has it a an for from with this "
    "ward lane block site no not our my several भी में और है हैं के की का पर से को एक नहीं".split()
)


def _keywords(members) -> list[str]:
    counts = Counter()
    for complaint in members:
        counts.update(set(tokens(normalize_text(complaint.text))))
    candidates = [word for word in counts if len(word) > 1 and word not in _STOP and not word.isdecimal()]
    return sorted(candidates, key=lambda word: (-counts[word], word))[:6]


def _identities(previous, groups, old_members, tag):
    if not previous or not groups:
        return {}
    scores = np.zeros((len(previous), len(groups)))
    member_ids = [group.ids for group in groups]
    for row, cluster in enumerate(previous):
        old = old_members[cluster.id]
        for column, group in enumerate(groups):
            if cluster.department_id != group.members[0].department_id:
                continue
            new = member_ids[column]
            overlap = len(old & new) / len(old | new)
            if overlap >= 0.4:
                scores[row, column] = 0.5 + overlap
            elif (
                overlap > 0 and cluster.fingerprint.startswith(f"v1:{tag}:")
                and len(cluster.centroid) == len(group.centroid)
            ):
                similarity = float(group.centroid @ cluster.centroid)
                if similarity >= 0.90:
                    scores[row, column] = overlap
    rows, columns = linear_sum_assignment(scores, maximize=True)
    return {int(column): previous[row] for row, column in zip(rows, columns) if scores[row, column] > 0}


def fingerprint(members, tag: str) -> str:
    contents = "\n".join(
        f"{member.id}:{digest(normalize_text(member.text))}" for member in members
    )
    return f"v1:{tag}:{digest(contents)}"


def save_groups(session, complaints, groups, tag: str) -> list[tuple[Cluster, list]]:
    previous = list(session.scalars(select(Cluster).where(Cluster.active).order_by(Cluster.id)))
    old_members = defaultdict(set)
    for complaint in complaints:
        if complaint.cluster_id is not None:
            old_members[complaint.cluster_id].add(complaint.id)
    reused = _identities(previous, groups, old_members, tag)
    retained = {cluster.id for cluster in reused.values()}
    for cluster in previous:
        if cluster.id not in retained:
            cluster.active = False

    published = []
    for index, group in enumerate(groups):
        cluster = reused.get(index)
        if cluster is None:
            cluster = Cluster(
                department_id=group.members[0].department_id,
                stable_key=f"cluster-{uuid4().hex}",
            )
            session.add(cluster)
        keywords = _keywords(group.members)
        cluster.keywords = keywords
        cluster.title = " · ".join(keywords[:3]).capitalize() or "Complaint group"
        cluster.fingerprint = fingerprint(group.members, tag)
        cluster.centroid = group.centroid.tolist()
        cluster.updated_at = utcnow()
        published.append((cluster, group.members))

    session.flush()
    for cluster, members in published:
        for complaint in members:
            complaint.cluster_id = cluster.id
    return published
