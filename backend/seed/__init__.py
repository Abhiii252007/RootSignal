"""Demo seeding and offline synthetic evaluation fixtures."""

from collections.abc import Callable, Mapping
from secrets import token_urlsafe
from typing import TYPE_CHECKING

from .fixtures import DEMO_EMAILS, DemoFixtures, build_fixtures

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

__all__ = ["DEMO_EMAILS", "DemoFixtures", "build_fixtures", "seed_demo"]


def seed_demo(
    session: "Session",
    password_hasher: Callable[[str], str],
    password_by_role: Mapping[str, str],
) -> int:
    """Insert missing fixtures and return the number of complaints added.

    The caller owns the transaction. Passwords are required only for demo
    accounts being created. Existing accounts, tickets, and history are kept.
    """
    from sqlalchemy import select

    from backend.app.models import Complaint, ComplaintStatusHistory, Department, User, Ward

    fixtures = build_fixtures()
    roles = {email: role for role, email in DEMO_EMAILS.items()}
    identities = dict(roles)
    for email in fixtures.citizen_emails.values():
        identities.setdefault(email, "citizen")
    users = {
        user.email: user
        for user in session.scalars(select(User).where(User.email.in_(identities)))
    }
    missing_demo_roles = [
        role for email, role in roles.items()
        if email not in users and not password_by_role.get(role)
    ]
    if missing_demo_roles:
        raise ValueError("Missing demo passwords for " + ", ".join(missing_demo_roles))

    for email, role in identities.items():
        if email in users:
            continue
        is_demo = email in roles
        name = f"Demo {role.title()}" if is_demo else f"Synthetic {email.split('@')[0].title()}"
        password = password_by_role[role] if is_demo else token_urlsafe(32)
        user = User(
            email=email, name=name, role=role, active=is_demo,
            password_hash=password_hasher(password), created_at=fixtures.reports[0]["created_at"],
        )
        session.add(user)
        users[email] = user

    report_ids = [report["id"] for report in fixtures.reports]
    existing_report_ids = set(
        session.scalars(select(Complaint.id).where(Complaint.id.in_(report_ids)))
    )
    missing_reports = [
        report for report in fixtures.reports if report["id"] not in existing_report_ids
    ]
    if not missing_reports:
        session.flush()
        return 0

    def reference_ids(model, names):
        existing = {
            row.name: row for row in session.scalars(select(model).where(model.name.in_(names.values())))
        }
        for name in names.values():
            if name not in existing:
                row = model(name=name)
                session.add(row)
                existing[name] = row
        session.flush()
        return {fixture_id: existing[name].id for fixture_id, name in names.items()}

    department_ids = reference_ids(Department, fixtures.departments)
    ward_ids = reference_ids(Ward, fixtures.wards)
    user_ids = {
        fixture_id: users[email].id for fixture_id, email in fixtures.citizen_emails.items()
    }
    user_ids[fixtures.officer_id] = users[DEMO_EMAILS["officer"]].id

    session.add_all(
        Complaint(
            **{
                **report,
                "department_id": department_ids[report["department_id"]],
                "ward_id": ward_ids[report["ward_id"]],
                "citizen_id": user_ids[report["citizen_id"]],
                "assignee_id": user_ids.get(report["assignee_id"]),
            }
        )
        for report in missing_reports
    )
    session.flush()
    session.add_all(
        ComplaintStatusHistory(
            complaint_id=report["id"], **{**transition, "actor_id": user_ids[transition["actor_id"]]}
        )
        for report in missing_reports
        for transition in fixtures.history_by_report_id[report["id"]]
    )
    session.flush()
    return len(missing_reports)
