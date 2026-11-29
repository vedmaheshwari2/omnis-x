"""Demo accounts (one per role) for local evaluation. Disabled with OMNIS_DEMO_ACCOUNTS=0 (existing demo
accounts are then suspended)."""
from __future__ import annotations

from sqlalchemy import delete, select

from . import config, models as M
from .auth import hash_password, utcnow, verify_password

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


def _ensure_default_org(db) -> str | None:
    org = db.scalar(select(M.Organisation).order_by(M.Organisation.created_at))
    if org is None:
        org = M.Organisation(id=M.next_id(db, "ORG"), name="OMNIS Operations", is_demo=False, created_at=utcnow())
        db.add(org)
        db.flush()
        db.add(M.Team(id=M.next_id(db, "TEAM"), name="Investigations Team", org_id=org.id, is_demo=False, created_at=utcnow()))
        db.flush()
    return org.id


def _seed_primary_admin(db) -> None:
    if not (config.PRIMARY_ADMIN_EMAIL and config.PRIMARY_ADMIN_PASSWORD):
        return
    u = db.scalar(select(M.User).where(M.User.email == config.PRIMARY_ADMIN_EMAIL))
    if u is None:
        handle = config.PRIMARY_ADMIN_EMAIL.split("@")[0][:40] or "primary.admin"
        if db.scalar(select(M.User).where(M.User.handle == handle)):
            handle = f"{handle}.admin"
        u = M.User(
            id="USR-primary-admin",
            handle=handle,
            display_name=config.PRIMARY_ADMIN_NAME,
            email=config.PRIMARY_ADMIN_EMAIL,
            role="admin",
            is_demo=False,
            status="active",
            org_id=_ensure_default_org(db),
            password_hash=hash_password(config.PRIMARY_ADMIN_PASSWORD),
            created_at=utcnow(),
        )
        db.add(u)
        db.flush()
    else:
        u.role = "admin"
        u.status = "active"
        u.is_demo = False
        if not u.password_hash or not verify_password(config.PRIMARY_ADMIN_PASSWORD, u.password_hash):
            u.password_hash = hash_password(config.PRIMARY_ADMIN_PASSWORD)
        if not u.org_id:
            u.org_id = _ensure_default_org(db)
    # Remove any investigator approval notifications routed to other admin accounts.
    db.execute(
        delete(M.Notification).where(
            M.Notification.title == "Official account awaiting approval",
            M.Notification.user_id != u.id,
        )
    )


def seed_accounts() -> None:
    from .db import SessionLocal

    db = SessionLocal()
    try:
        if not config.DEMO_ACCOUNTS:
            demo_ids = [u.id for u in db.scalars(select(M.User).where(M.User.is_demo.is_(True)))]
            if demo_ids:
                db.execute(delete(M.Session).where(M.Session.user_id.in_(demo_ids)))
                db.execute(delete(M.Notification).where(M.Notification.user_id.in_(demo_ids)))
                db.execute(delete(M.User).where(M.User.is_demo.is_(True)))
            _ensure_default_org(db)
            _seed_primary_admin(db)
            db.commit()
            from .services.seed_cases import ensure_operational_cases
            ensure_operational_cases(db)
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
        _seed_primary_admin(db)
        db.commit()
    finally:
        db.close()


def default_org_id(db) -> str | None:
    org = db.scalar(select(M.Organisation).order_by(M.Organisation.created_at))
    return org.id if org else None
