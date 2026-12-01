"""Run RootSignal analysis on the independent synthetic seed answer key."""

import argparse
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
from sqlalchemy import select

from backend.app.db import create_database, upgrade_database
from backend.app.ml.embeddings import Embedder
from backend.app.ml.pipeline import _analyze
from backend.app.ml.repeats import predict_repeats, repeat_candidates, resolved_events, thresholds
from backend.app.models import Alert, Complaint
from backend.seed import DEMO_EMAILS, build_fixtures, seed_demo


def ratio(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def classification(expected, predicted):
    true_positives = len(expected & predicted)
    precision = ratio(true_positives, len(predicted))
    recall = ratio(true_positives, len(expected))
    return precision, recall, ratio(2 * precision * recall, precision + recall)


def repeat_metrics(expected, predicted, ids):
    expected = {key: value for key, value in expected.items() if key in ids}
    predicted = {key: value for key, value in predicted.items() if key in ids}
    precision, recall, f1 = classification(expected.keys(), predicted.keys())
    correct_links = sum(predicted.get(key) == value for key, value in expected.items())
    return precision, recall, f1, len(predicted), len(expected), correct_links


def format_repeat(metrics):
    precision, recall, f1, flagged, planted, exact = metrics
    return (f"precision={precision:.3f} recall={recall:.3f} F1={f1:.3f} "
            f"flagged={flagged} planted={planted} exact_links={exact}/{planted}")



def evaluate(show_sweep):
    fixtures = build_fixtures()
    engine, sessions = create_database("sqlite:///:memory:")
    upgrade_database(engine)
    latest = max(report["created_at"].date() for report in fixtures.reports)
    as_of = latest + timedelta(days=7 - latest.weekday())
    with sessions.begin() as session:
        # The evaluation database is transient and does not serve requests.
        seed_demo(session, lambda _: "evaluation-fixture", dict.fromkeys(DEMO_EMAILS, "evaluation"))
        result = _analyze(session, as_of, label=False)
        rows = list(session.scalars(select(Complaint).order_by(Complaint.id)))
        alerts = list(session.scalars(select(Alert)))
        embedder = Embedder()
        vectors = embedder.cached(session, [row.text for row in rows])
        candidates = repeat_candidates(rows, vectors, resolved_events(session))

    actual = [fixtures.cause_by_report_id.get(row.id, "background") for row in rows]
    assigned = [row.cluster_id for row in rows]
    distributions = defaultdict(Counter)
    for cluster, label in zip(assigned, actual):
        distributions[cluster][label] += 1
    purity = ratio(sum(max(labels.values()) for labels in distributions.values()), len(rows))
    print(f"Embedding backend: {result['embedding_backend']}")
    print(f"Reports: {len(rows)} | Department clusters: {result['clusters']} | Noise: {actual.count('background')}")
    print(f"Cluster purity (all rows): {purity:.3f}")
    print(f"Adjusted Rand index: {adjusted_rand_score(actual, assigned):.3f}")
    print(f"Normalized mutual information: {normalized_mutual_info_score(actual, assigned):.3f}")

    holdout_start = as_of - timedelta(weeks=3)
    tuning = {row.id for row in rows if row.created_at.date() < holdout_start}
    holdout = {row.id for row in rows} - tuning
    user_minimum, ward_minimum = thresholds(embedder)
    expected = fixtures.repeat_of_by_report_id
    predicted = predict_repeats(candidates, user_minimum, ward_minimum)
    assert predicted == {row.id: row.repeat_of_id for row in rows if row.repeat_of_id is not None}
    print(f"Repeat thresholds: same user {user_minimum:.2f}, ward only {ward_minimum:.2f}")
    for name, ids in (("all", tuning | holdout), ("first five weeks", tuning), ("last three weeks", holdout)):
        print(f"Repeat flags ({name}): {format_repeat(repeat_metrics(expected, predicted, ids))}")
    users = {row.id: row.citizen_id for row in rows}
    for ward_only, relationship in ((False, "same user"), (True, "ward only")):
        group = {
            key: parent for key, parent in expected.items()
            if (users[key] != users[parent]) == ward_only
        }
        detected = {
            key: parent for key, parent in predicted.items()
            if (users[key] != users[parent]) == ward_only
        }
        print(f"Repeat flags (last three weeks, {relationship}): "
              f"{format_repeat(repeat_metrics(group, detected, holdout))}")
    if show_sweep:
        print("Repeat threshold sweep (first five weeks, ranked by precision then F1; minimum recall 0.50)")
        trials = []
        for user in range(30, 86, 5):
            for ward in range(user + 5, 96, 5):
                prediction = predict_repeats(candidates, user / 100, ward / 100)
                metrics = repeat_metrics(expected, prediction, tuning)
                if metrics[1] >= 0.50:
                    trials.append((metrics[0], metrics[2], user, ward, metrics))
        ranked = sorted(trials, reverse=True)
        for _, _, user, ward, metrics in ranked[:12]:
            print(f"  user={user / 100:.2f} ward={ward / 100:.2f}  {format_repeat(metrics)}")

        if ranked:
            _, _, user, ward, _ = ranked[0]
            chosen = predict_repeats(candidates, user / 100, ward / 100)
            print(f"Top early-split thresholds (user {user / 100:.2f}, ward {ward / 100:.2f})")
            for name, ids in (("all", tuning | holdout), ("last three weeks", holdout)):
                print(f"  {name}: {format_repeat(repeat_metrics(expected, chosen, ids))}")

    predicted_alerts = {
        (distributions[alert.cluster_id].most_common(1)[0][0], alert.week)
        for alert in alerts
    }
    precision, recall, _ = classification(fixtures.spike_labels, predicted_alerts)
    print(f"Weekly alerts: {len(alerts)} cluster alerts, {len(predicted_alerts)} distinct mapped cause/weeks, "
          f"{len(fixtures.spike_labels)} planted. Cause/week precision={precision:.3f} recall={recall:.3f}")
    print("Synthetic in-sample clustering. Repeat threshold diagnostics use a temporal split of the same fixtures.")
    engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sweep", action="store_true", help="print repeat threshold comparisons on earlier weeks")
    evaluate(parser.parse_args().sweep)
