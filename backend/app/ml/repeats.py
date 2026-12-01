"""Link reports to feasible earlier closures in the same department."""

import os
import re
from bisect import bisect_left
from collections import defaultdict
from datetime import timedelta
from typing import NamedTuple

import numpy as np
from sqlalchemy import or_, select

from backend.app.models import Complaint, ComplaintStatusHistory

from .embeddings import FALLBACK, normalize_text

_LOCATION = re.compile(r"(?<!\w)(lane|block|site|गली|ब्लॉक|परिसर)\s*(?:no\.?\s*|#\s*)?(\d{1,6})(?!\w)")
_LOCATION_ALIASES = {"गली": "lane", "ब्लॉक": "block", "परिसर": "site"}


class Candidate(NamedTuple):
    prior_id: int
    score: float
    ward_only: bool


def _address(text):
    locations = {
        (_LOCATION_ALIASES.get(kind, kind), int(number))
        for kind, number in _LOCATION.findall(normalize_text(text))
    }
    return next(iter(locations)) if len(locations) == 1 else None


def _repeat_score(similarity, shared_ward, address, prior_address):
    if address is None or prior_address is None:
        return similarity
    if address != prior_address:
        # Similar symptoms at clearly different addresses are weaker evidence.
        return similarity - 0.45
    if shared_ward:
        return 0.35 + 0.65 * similarity
    return similarity


def thresholds(embedder) -> tuple[float, float]:
    fallback = embedder.name == FALLBACK
    defaults = {
        "ROOTSIGNAL_REPEAT_THRESHOLD": "0.55" if fallback else "0.64",
        "ROOTSIGNAL_WARD_REPEAT_THRESHOLD": "0.60" if fallback else "0.74",
    }
    values = []
    for name, default in defaults.items():
        value = float(os.getenv(name, default))
        if not 0 <= value <= 1:
            raise ValueError(f"{name} must be between zero and one")
        values.append(value)
    return values[0], values[1]


def resolved_events(session):
    history = ComplaintStatusHistory
    return list(session.execute(
        select(history.complaint_id, history.created_at)
        .join(Complaint, Complaint.id == history.complaint_id)
        .where(history.status == "resolved", Complaint.deleted_at.is_(None),
               or_(history.previous_status.is_(None), history.previous_status != "resolved"))
        .order_by(history.created_at, history.id)
    ))


def repeat_candidates(complaints, vectors, events) -> dict[int, list[Candidate]]:
    """Return the strongest feasible closure for each relationship and each new report."""
    window = timedelta(days=max(1, int(os.getenv("ROOTSIGNAL_REPEAT_WINDOW_DAYS", "14"))))
    by_id = {complaint.id: index for index, complaint in enumerate(complaints)}
    by_location = defaultdict(list)
    by_citizen = defaultdict(list)
    for complaint_id, resolved_at in events:
        index = by_id.get(complaint_id)
        if index is None:
            continue
        prior = complaints[index]
        if resolved_at < prior.created_at:
            continue
        by_location[prior.department_id, prior.ward_id].append((resolved_at, index))
        by_citizen[prior.department_id, prior.citizen_id].append((resolved_at, index))

    def in_window(history, created_at):
        start = bisect_left(history, (created_at - window, -1))
        stop = bisect_left(history, (created_at, -1))
        return history[start:stop]

    addresses = [_address(complaint.text) for complaint in complaints]
    found = {}
    for index, complaint in enumerate(complaints):
        ward_history = by_location[complaint.department_id, complaint.ward_id]
        user_history = by_citizen[complaint.department_id, complaint.citizen_id]
        candidates = {}
        for history in (ward_history, user_history):
            for timestamp, prior in in_window(history, complaint.created_at):
                if prior != index and (prior not in candidates or timestamp > candidates[prior]):
                    candidates[prior] = timestamp
        if not candidates:
            continue
        positions = list(candidates)
        similarities = np.einsum("ij,j->i", vectors[positions], vectors[index])
        best = {}
        for prior, similarity in zip(positions, similarities):
            previous = complaints[prior]
            ward_only = previous.citizen_id != complaint.citizen_id
            score = _repeat_score(
                float(similarity), complaint.ward_id == previous.ward_id,
                addresses[index], addresses[prior],
            )
            rank = (score, candidates[prior], -previous.id)
            if ward_only not in best or rank > best[ward_only]:
                best[ward_only] = rank
        found[complaint.id] = [
            Candidate(prior_id=-negative_id, score=score, ward_only=ward_only)
            for ward_only, (score, _, negative_id) in best.items()
        ]
    return found


def predict_repeats(candidates, user_minimum: float, ward_minimum: float) -> dict[int, int]:
    predictions = {}
    for complaint_id, options in candidates.items():
        qualifying = [
            option for option in options
            if option.score >= (ward_minimum if option.ward_only else user_minimum)
        ]
        if qualifying:
            strongest = max(qualifying, key=lambda option: (option.score, not option.ward_only))
            predictions[complaint_id] = strongest.prior_id
    return predictions
