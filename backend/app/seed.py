"""Demo accounts (one per role) for local evaluation. Disabled with OMNIS_DEMO_ACCOUNTS=0 (existing demo
accounts are then suspended)."""
from __future__ import annotations

from sqlalchemy import select

from . import config, models as M
from .auth import hash_password, utcnow

DEMO_USERS = [
    # handle, display name, email, role, team key
    ("admin", "Asha Menon (Admin)", "admin@omnis.demo", "admin", None),
    ("supervisor.a", "Insp. Kavita Rao (Supervisor, Team A)", "supervisor.a@omnis.demo", "supervisor", "A"),
    ("detective.a", "SI Arjun Patil (Detective, Team A)", "detective.a@omnis.demo", "investigator", "A"),
    ("analyst.a", "Neha Joshi (Analyst, Team A)", "analyst.a@omnis.demo", "analyst", "A"),
    ("detective.b", "SI Farhan Qureshi (Detective, Team B)", "detective.b@omnis.demo", "investigator", "B"),
    ("supervisor.b", "Insp. Meera Iyer (Supervisor, Team B)", "supervisor.b@omnis.demo", "supervisor", "B"),
    ("auditor", "Rohan Das (Auditor)", "auditor@omnis.demo", "auditor", None),
    ("citizen", "Priya S. (Citizen reporter)", "citizen@omnis.demo", "citizen", None),
]


def demo_org_and_teams(db) -> tuple[M.Organisation, dict[str, M.Team]]:
    org = db.scalar(select(M.Organisation).where(M.Organisation.name == "Demo Cyber Cell (DEMO)"))
    if org is None:
        org = M.Organisation(id=M.next_id(db, "ORG"), name="Demo Cyber Cell (DEMO)", is_demo=True, created_at=utcnow())
        db.add(org)
        db.flush()
    teams = {}
    for key in ("A", "B"):
        name = f"Team {key}"
        t = db.scalar(select(M.Team).where(M.Team.name == name, M.Team.org_id == org.id))
        if t is None:
            t = M.Team(id=M.next_id(db, "TEAM"), name=name, org_id=org.id, is_demo=True, created_at=utcnow())
            db.add(t)
            db.flush()
        teams[key] = t
    return org, teams


def seed_accounts() -> None:
    from .db import SessionLocal

    db = SessionLocal()
    try:
        if not config.DEMO_ACCOUNTS:
            for u in db.scalars(select(M.User).where(M.User.is_demo.is_(True))):
                u.status = "suspended"
            db.commit()
            return
        org, teams = demo_org_and_teams(db)
        for handle, name, email, role, team in DEMO_USERS:
            u = db.scalar(select(M.User).where(M.User.handle == handle))
            if u is None:
                u = M.User(id=f"USR-{handle}", handle=handle, display_name=name, email=email, role=role, is_demo=True,
                           password_hash=hash_password(config.DEMO_PASSWORD), status="active", created_at=utcnow())
                db.add(u)
            u.status = "active"
            u.org_id = org.id if role != "citizen" else None
            u.team_id = teams[team].id if team else None
        db.commit()
    finally:
        db.close()


def default_org_id(db) -> str | None:
    org = db.scalar(select(M.Organisation).order_by(M.Organisation.created_at))
    return org.id if org else None
