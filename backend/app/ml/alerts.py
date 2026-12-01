"""Weekly spike detection over completed Monday-to-Sunday UTC weeks."""

from collections import Counter
from datetime import timedelta

from sqlalchemy import select

from backend.app.models import Alert

MIN_COUNT = 5
BASELINE_WEEKS = 4
GROWTH_MULTIPLIER = 1.5


def week_start(date):
    return date - timedelta(days=date.weekday())


def weekly_spike(members, as_of):
    latest = week_start(as_of) - timedelta(weeks=1)
    counts = Counter(week_start(member.created_at.date()) for member in members)
    current = counts[latest]
    if current < MIN_COUNT:
        return None
    beginning = latest - timedelta(weeks=BASELINE_WEEKS)
    # Require at least one observed week before the week under review.
    first = min(counts)
    if first >= latest:
        return None
    beginning = max(beginning, first)
    lookback = (latest - beginning).days // 7
    baseline = sum(counts[latest - timedelta(weeks=offset)] for offset in range(1, lookback + 1))
    baseline /= lookback
    if current > GROWTH_MULTIPLIER * baseline:
        return latest.isoformat(), current, round(baseline, 2)
    return None


def save_alerts(session, groups, as_of) -> int:
    week = (week_start(as_of) - timedelta(weeks=1)).isoformat()
    existing = {
        alert.cluster_id: alert
        for alert in session.scalars(select(Alert).where(Alert.week == week))
    }
    count = 0
    for cluster, members in groups:
        result = weekly_spike(members, as_of)
        if result is None:
            continue
        _, current, baseline = result
        alert = existing.pop(cluster.id, None)
        if alert is None:
            alert = Alert(cluster_id=cluster.id, week=week)
            session.add(alert)
        alert.current_count = current
        alert.baseline_count = baseline
        count += 1
    for alert in existing.values():
        if alert.state == "open":
            session.delete(alert)
    return count
