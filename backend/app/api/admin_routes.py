"""Admin console & case management: user approval, roles, MFA reset, teams, organisations, case assignment,
cross-organisation sharing and the audit log."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import auth as A, config, models as M
from ..access import Ctx, check_read_inv, require_official, require_roles
from ..db import get_db
from ..services import cloud_memory, mailer, pipeline

router = APIRouter(prefix="/api")
admin_only = require_roles("admin")
_STATUS_ORDER = {"pending": 0, "active": 1, "rejected": 2, "suspended": 3}


def _is_protected_admin(u: M.User) -> bool:
    return u.role == "admin" or bool(config.PRIMARY_ADMIN_EMAIL and u.email.lower() == config.PRIMARY_ADMIN_EMAIL)


def _temp_password() -> str:
    return f"Omx-{secrets.token_urlsafe(9)}7a"


@router.get("/admin/users")
def list_users(ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    cloud_memory.sync_state(db)
    is_approver = not config.PRIMARY_ADMIN_EMAIL or ctx.user.email.lower() == config.PRIMARY_ADMIN_EMAIL
    rows = [
        u for u in db.scalars(select(M.User))
        if is_approver or u.status != "pending"
    ]
    rows.sort(key=lambda u: (_STATUS_ORDER.get(u.status, 9), -(u.created_at.timestamp() if u.created_at else 0)))
    return [{**A.user_public(u, db), "requested_note": u.requested_note, "locked": bool(u.locked_until and u.locked_until > A.utcnow()),
             "protected": _is_protected_admin(u)}
            for u in rows]


class NewUser(BaseModel):
    email: str = Field(..., max_length=200)
    display_name: str = Field(..., min_length=2, max_length=128)
    role: Literal["citizen", "analyst", "investigator", "supervisor", "auditor", "admin"]
    team_id: Optional[str] = None
    org_id: Optional[str] = None


@router.post("/admin/users")
def create_user(body: NewUser, bg: BackgroundTasks, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    if body.role == "admin":
        raise HTTPException(403, "Administrator is the highest role and cannot be created or assigned here.")
    email = body.email.strip().lower()
    if db.scalar(select(M.User).where(M.User.email == email)):
        raise HTTPException(409, "Email already registered.")
    pw = _temp_password()
    handle = email.split("@")[0][:40]
    if db.scalar(select(M.User).where(M.User.handle == handle)):
        handle = f"{handle}.{secrets.token_hex(2)}"
    u = M.User(id=f"USR-{secrets.token_hex(5)}", handle=handle, display_name=body.display_name, email=email, role=body.role, status="active",
               team_id=body.team_id, org_id=body.org_id or ctx.user.org_id, password_hash=A.hash_password(pw), created_at=A.utcnow())
    db.add(u)
    email_sent = False
    if mailer.configured():
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.add(M.LoginCode(email=f"reset:{email}", code_hash=A._hash(code), expires_at=A.utcnow() + timedelta(minutes=15)))
        email_sent = True
    A.audit(db, "user_created", u.id, {"role": body.role})
    db.commit()
    bg.add_task(cloud_memory.save_user, u)
    if email_sent:
        bg.add_task(
            mailer.send_email,
            email,
            "OMNIS X: Set your account password",
            f"An administrator created an OMNIS X account for {email} (role: {body.role}).\n\nUse code {code} on 'Forgot password' within 15 minutes to set your password and complete two-factor authentication setup.",
        )
        return {"user": A.user_public(u, db), "email_sent": True, "note": f"A password setup code was sent to {email}."}
    if config.DEMO_ACCOUNTS:
        return {"user": A.user_public(u, db), "temporary_password": pw,
                "note": "Share this temporary password securely; it is shown once. Officials set up two-factor authentication at first sign-in."}
    return {"user": A.user_public(u, db), "email_sent": False,
            "note": "User created. Configure OMNIS_RESEND_API_KEY or OMNIS_SMTP_HOST so they can request a password code via email."}


class UserPatch(BaseModel):
    status: Optional[Literal["pending", "active", "rejected", "suspended"]] = None
    role: Optional[Literal["citizen", "analyst", "investigator", "supervisor", "auditor", "admin"]] = None
    team_id: Optional[str] = None
    org_id: Optional[str] = None
    clear_team: bool = False
    reason: Optional[str] = Field(None, max_length=500)


@router.patch("/admin/users/{uid}")
def patch_user(uid: str, body: UserPatch, bg: BackgroundTasks, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    u = db.get(M.User, uid)
    if u is None:
        cloud_memory.sync_state(db)
        u = db.get(M.User, uid)
    if u is None:
        raise HTTPException(404, "User not found")
    if _is_protected_admin(u):
        raise HTTPException(403, "Administrator is the highest role and cannot be edited or suspended.")
    if u.status == "pending" and config.PRIMARY_ADMIN_EMAIL and ctx.user.email.lower() != config.PRIMARY_ADMIN_EMAIL:
        raise HTTPException(403, "Investigator approval requests can only be handled by the primary administrator.")
    if body.role == "admin":
        raise HTTPException(403, "Administrator is the highest role and cannot be assigned here.")
    changes = body.model_dump(exclude_none=True)
    prev_status = u.status
    if body.status:
        u.status = body.status
        if body.status in ("suspended", "rejected"):
            for s in db.scalars(select(M.Session).where(M.Session.user_id == u.id, M.Session.revoked.is_(False))):
                s.revoked = True
        if body.status == "rejected" and body.reason:
            clean_reason = body.reason.strip()
            if clean_reason:
                u.requested_note = f"{u.requested_note} · Rejected: {clean_reason}".strip(" ·")
        if body.status == "active":
            u.locked_until = None
            u.failed_logins = 0
            pipeline.notify(db, "Account approved", "You can now sign in.", "info", "/", user_id=u.id)
        if body.status in ("active", "rejected"):
            for n in db.scalars(select(M.Notification).where(M.Notification.title == "Official account awaiting approval")):
                if f"({u.email.lower()})" in n.body.lower():
                    db.delete(n)
    if body.role:
        u.role = body.role
    if body.team_id:
        if db.get(M.Team, body.team_id) is None:
            raise HTTPException(400, "Unknown team")
        u.team_id = body.team_id
    if body.clear_team:
        u.team_id = None
    if body.org_id:
        if db.get(M.Organisation, body.org_id) is None:
            raise HTTPException(400, "Unknown organisation")
        u.org_id = body.org_id
    if u.status == "active" and u.role in A.OFFICIAL_ROLES and not body.clear_team:
        if not u.org_id and not body.org_id:
            non_demo_orgs = list(db.scalars(select(M.Organisation).where(M.Organisation.is_demo.is_(False))))
            if len(non_demo_orgs) == 1:
                u.org_id = non_demo_orgs[0].id
        if u.org_id and not u.team_id and not body.team_id:
            org_teams = list(db.scalars(select(M.Team).where(M.Team.org_id == u.org_id, M.Team.is_demo.is_(False))))
            if len(org_teams) == 1:
                u.team_id = org_teams[0].id
    A.audit(db, "user_rejected" if body.status == "rejected" else "user_updated", u.id, changes)
    db.commit()
    bg.add_task(cloud_memory.save_user, u)
    if prev_status != u.status:
        if u.status == "active":
            bg.add_task(
                mailer.send_email,
                u.email,
                "OMNIS X: Your investigator account was approved",
                "Your OMNIS X investigator account has been approved. Sign in at /login/official to set up two-factor authentication.",
            )
        elif u.status == "rejected":
            why = f"\nReason: {body.reason.strip()}" if body.reason and body.reason.strip() else ""
            bg.add_task(
                mailer.send_email,
                u.email,
                "OMNIS X: Investigator account request rejected",
                f"Your OMNIS X investigator account request was not approved.{why}",
            )
    out = A.user_public(u, db)
    out["requested_note"] = u.requested_note
    out["protected"] = _is_protected_admin(u)
    return out


@router.delete("/admin/users/{uid}")
def delete_user(uid: str, bg: BackgroundTasks, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    u = db.get(M.User, uid)
    if u is None:
        cloud_memory.sync_state(db)
        u = db.get(M.User, uid)
    if u is None:
        raise HTTPException(404, "User not found")
    if _is_protected_admin(u):
        raise HTTPException(403, "Administrator is the highest role and cannot be deleted.")
    if config.PRIMARY_ADMIN_EMAIL and ctx.user.email.lower() != config.PRIMARY_ADMIN_EMAIL:
        raise HTTPException(403, "Only the primary administrator can remove user records.")
    if u.status == "active":
        raise HTTPException(400, "Reject or suspend an active account before deleting it.")
    for s in db.scalars(select(M.Session).where(M.Session.user_id == u.id)):
        db.delete(s)
    for n in db.scalars(select(M.Notification).where(M.Notification.title == "Official account awaiting approval")):
        if f"({u.email.lower()})" in n.body.lower():
            db.delete(n)
    db.delete(u)
    A.audit(db, "user_deleted", uid, {"email": u.email})
    db.commit()
    cloud_memory.delete_user(uid)
    return {"deleted": uid}


@router.post("/admin/users/{uid}/reset-mfa")
def reset_mfa(uid: str, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    u = db.get(M.User, uid)
    if u is None:
        raise HTTPException(404, "User not found")
    if _is_protected_admin(u):
        raise HTTPException(403, "Administrator is the highest role and cannot be edited or reset.")
    u.mfa_enabled, u.mfa_secret = False, ""
    A.audit(db, "mfa_reset", u.id, {})
    db.commit()
    cloud_memory.save_user(u)
    return {"ok": True, "note": "The user will enrol a new authenticator at next sign-in."}


@router.post("/admin/users/{uid}/reset-password")
def reset_password(uid: str, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    u = db.get(M.User, uid)
    if u is None:
        cloud_memory.sync_state(db)
        u = db.get(M.User, uid)
    if u is None:
        raise HTTPException(404, "User not found")
    if _is_protected_admin(u):
        raise HTTPException(403, "Administrator is the highest role and cannot be edited or reset.")
    if not mailer.configured():
        raise HTTPException(503, "Email service is not configured. Set OMNIS_RESEND_API_KEY or OMNIS_SMTP_HOST to send password reset codes.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.add(M.LoginCode(email=f"reset:{u.email}", code_hash=A._hash(code), expires_at=A.utcnow() + timedelta(minutes=15)))
    u.locked_until, u.failed_logins = None, 0
    for s in db.scalars(select(M.Session).where(M.Session.user_id == u.id)):
        s.revoked = True
    A.audit(db, "password_reset", u.id, {"sent_to": u.email})
    db.commit()
    if not mailer.send_email(
        u.email,
        "OMNIS X: Password reset verification code",
        f"An administrator initiated a password reset for your OMNIS X account.\n\nYour 6-digit password reset code is: {code}\n\nUse 'Forgot password' on the sign-in page within 15 minutes to set a new password.",
    ):
        raise HTTPException(503, f"Could not send password reset code to {u.email}.")
    return {"sent": True, "email": u.email, "note": f"A 6-digit password reset code was sent to {u.email}."}


# ------------------------------------------------------------------ organisations & teams
@router.get("/orgs")
def list_orgs(ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    cloud_memory.sync_state(db)
    return [{"id": o.id, "name": o.name, "is_demo": o.is_demo, "teams": [{"id": t.id, "name": t.name} for t in db.scalars(select(M.Team).where(M.Team.org_id == o.id))]}
            for o in db.scalars(select(M.Organisation).order_by(M.Organisation.name))]


class NameBody(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    org_id: Optional[str] = None


@router.post("/admin/orgs")
def create_org(body: NameBody, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    if db.scalar(select(M.Organisation).where(M.Organisation.name == body.name.strip())):
        raise HTTPException(409, "Organisation exists")
    o = M.Organisation(id=M.next_id(db, "ORG"), name=body.name.strip(), created_at=A.utcnow())
    db.add(o)
    A.audit(db, "org_created", o.id, {"name": o.name})
    db.commit()
    cloud_memory.save_orgs_teams(db)
    return {"id": o.id}


@router.post("/admin/teams")
def create_team(body: NameBody, ctx: Ctx = Depends(admin_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    org = body.org_id or ctx.user.org_id
    if not org or db.get(M.Organisation, org) is None:
        raise HTTPException(400, "Choose an organisation")
    t = M.Team(id=M.next_id(db, "TEAM"), name=body.name.strip(), org_id=org, created_at=A.utcnow())
    db.add(t)
    A.audit(db, "team_created", t.id, {"name": t.name, "org": org})
    db.commit()
    cloud_memory.save_orgs_teams(db)
    return {"id": t.id}


@router.get("/officials")
def list_officials(ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Minimal directory for assignment pickers (no contact details)."""
    return [{"id": u.id, "name": u.display_name, "role": u.role, "team_id": u.team_id, "org_id": u.org_id}
            for u in db.scalars(select(M.User).where(M.User.status == "active", M.User.role.in_(["analyst", "investigator", "supervisor"])))]


# ------------------------------------------------------------------ case assignment & sharing
def _can_manage_case(ctx: Ctx, inv: M.Investigation) -> bool:
    u = ctx.user
    return u.role == "admin" or (u.role == "supervisor" and inv.id in ctx.write_inv_ids)


def _case_meta(db: Session, inv: M.Investigation) -> dict[str, Any]:
    team = db.get(M.Team, inv.team_id) if inv.team_id else None
    owner = db.get(M.User, inv.owner_id) if inv.owner_id else None
    org = db.get(M.Organisation, inv.org_id) if inv.org_id else None
    assigns = []
    for a in db.scalars(select(M.CaseAssignment).where(M.CaseAssignment.investigation_id == inv.id)):
        who = db.get(M.User, a.user_id) if a.user_id else None
        t = db.get(M.Team, a.team_id) if a.team_id else None
        assigns.append({"id": a.id, "user_id": a.user_id, "user": who.display_name if who else None, "team_id": a.team_id, "team": t.name if t else None,
                        "case_role": a.case_role, "assigned_by": a.assigned_by, "created_at": a.created_at.isoformat() if a.created_at else None})
    shares = [{"id": s.id, "org_id": s.org_id, "org": (db.get(M.Organisation, s.org_id).name if db.get(M.Organisation, s.org_id) else s.org_id), "shared_by": s.shared_by,
               "note": s.note, "created_at": s.created_at.isoformat() if s.created_at else None}
              for s in db.scalars(select(M.CaseShare).where(M.CaseShare.investigation_id == inv.id))]
    return {"investigation_id": inv.id, "team_id": inv.team_id, "team": team.name if team else None, "owner_id": inv.owner_id, "owner": owner.display_name if owner else None,
            "org_id": inv.org_id, "org": org.name if org else None, "priority": inv.priority, "due_date": inv.due_date.isoformat() if inv.due_date else None,
            "assignments": assigns, "shares": shares}


@router.get("/investigations/{inv_id}/case")
def case_meta(inv_id: str, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = check_read_inv(db, ctx, inv_id)
    return {**_case_meta(db, inv), "can_manage": _can_manage_case(ctx, inv), "can_write": inv.id in ctx.write_inv_ids}


class CasePatch(BaseModel):
    team_id: Optional[str] = None
    owner_id: Optional[str] = None
    priority: Optional[Literal["low", "normal", "high", "urgent"]] = None
    due_date: Optional[str] = None


@router.patch("/investigations/{inv_id}/case")
def patch_case(inv_id: str, body: CasePatch, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, inv_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found")
    if not _can_manage_case(ctx, inv):
        raise HTTPException(403, "Only the case supervisor or an admin can change assignment.")
    if body.team_id:
        if db.get(M.Team, body.team_id) is None:
            raise HTTPException(400, "Unknown team")
        inv.team_id = body.team_id
    if body.owner_id:
        if db.get(M.User, body.owner_id) is None:
            raise HTTPException(400, "Unknown user")
        inv.owner_id = body.owner_id
    if body.priority:
        inv.priority = body.priority
    if body.due_date is not None:
        inv.due_date = datetime.fromisoformat(body.due_date) if body.due_date else None
    A.audit(db, "case_updated", inv.id, body.model_dump(exclude_none=True))
    pipeline.event(db, "status_changed", f"{inv.id} case details updated", actor="ANALYST", investigation_id=inv.id, description=str(body.model_dump(exclude_none=True)))
    db.commit()
    return _case_meta(db, inv)


class AssignBody(BaseModel):
    user_id: Optional[str] = None
    team_id: Optional[str] = None
    case_role: Literal["lead", "member", "reviewer"] = "member"


@router.post("/investigations/{inv_id}/assignments")
def add_assignment(inv_id: str, body: AssignBody, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, inv_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found")
    if not _can_manage_case(ctx, inv):
        raise HTTPException(403, "Only the case supervisor or an admin can assign.")
    if not body.user_id and not body.team_id:
        raise HTTPException(400, "Choose a user or a team")
    target_org = None
    if body.user_id:
        u = db.get(M.User, body.user_id)
        if u is None or u.role == "citizen":
            raise HTTPException(400, "Unknown official")
        target_org = u.org_id
    if body.team_id:
        t = db.get(M.Team, body.team_id)
        if t is None:
            raise HTTPException(400, "Unknown team")
        target_org = t.org_id
    shared = {s.org_id for s in db.scalars(select(M.CaseShare).where(M.CaseShare.investigation_id == inv.id))}
    if inv.org_id and target_org and target_org != inv.org_id and target_org not in shared:
        raise HTTPException(403, "That official belongs to another organisation. Share the case with their organisation first.")
    a = M.CaseAssignment(investigation_id=inv.id, user_id=body.user_id, team_id=body.team_id, case_role=body.case_role, assigned_by=ctx.user.handle, created_at=A.utcnow())
    db.add(a)
    A.audit(db, "case_assigned", inv.id, body.model_dump(exclude_none=True))
    pipeline.event(db, "status_changed", f"{inv.id} assignment added", actor="ANALYST", investigation_id=inv.id,
                   description=f"{body.case_role}: {body.user_id or body.team_id}", why="Case access follows explicit assignment.")
    if body.user_id:
        pipeline.notify(db, f"Assigned to {inv.id}", inv.title, "info", f"/lab?inv={inv.id}", user_id=body.user_id)
    db.commit()
    return _case_meta(db, inv)


@router.delete("/investigations/{inv_id}/assignments/{aid}")
def remove_assignment(inv_id: str, aid: int, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, inv_id)
    a = db.get(M.CaseAssignment, aid)
    if inv is None or a is None or a.investigation_id != inv_id:
        raise HTTPException(404, "Assignment not found")
    if not _can_manage_case(ctx, inv):
        raise HTTPException(403, "Only the case supervisor or an admin can change assignment.")
    db.delete(a)
    A.audit(db, "case_unassigned", inv.id, {"assignment": aid})
    db.commit()
    return _case_meta(db, inv)


class ShareBody(BaseModel):
    org_id: str
    note: str = Field("", max_length=500)


@router.post("/investigations/{inv_id}/share")
def share_case(inv_id: str, body: ShareBody, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, inv_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found")
    if not (ctx.user.role == "supervisor" and inv.id in ctx.write_inv_ids):
        raise HTTPException(403, "Only a supervisor of this case can share it with another organisation.")
    if db.get(M.Organisation, body.org_id) is None or body.org_id == inv.org_id:
        raise HTTPException(400, "Choose a different, existing organisation.")
    db.add(M.CaseShare(investigation_id=inv.id, org_id=body.org_id, shared_by=ctx.user.handle, note=body.note, created_at=A.utcnow()))
    A.audit(db, "case_shared", inv.id, {"org": body.org_id})
    pipeline.event(db, "status_changed", f"{inv.id} shared with {body.org_id}", actor="ANALYST", investigation_id=inv.id, description=body.note,
                   why="Cross-organisation sharing is explicit and recorded.")
    db.commit()
    return _case_meta(db, inv)


@router.delete("/investigations/{inv_id}/share/{sid}")
def unshare_case(inv_id: str, sid: int, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, inv_id)
    s = db.get(M.CaseShare, sid)
    if inv is None or s is None or s.investigation_id != inv_id:
        raise HTTPException(404, "Share not found")
    if not (ctx.user.role in ("supervisor", "admin") and (inv.id in ctx.write_inv_ids or ctx.user.role == "admin")):
        raise HTTPException(403, "Not allowed")
    db.delete(s)
    A.audit(db, "case_unshared", inv.id, {"org": s.org_id})
    db.commit()
    return _case_meta(db, inv)


# ------------------------------------------------------------------ audit log
@router.get("/admin/audit")
def audit_log(action: str = "", actor: str = "", target: str = "", limit: int = 300, ctx: Ctx = Depends(require_roles("admin", "auditor")),
              db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    stmt = select(M.AuditEvent).order_by(M.AuditEvent.id.desc())
    if action:
        stmt = stmt.where(M.AuditEvent.action.ilike(f"%{action}%"))
    if actor:
        stmt = stmt.where(M.AuditEvent.actor.ilike(f"%{actor}%"))
    if target:
        stmt = stmt.where(M.AuditEvent.target.ilike(f"%{target}%"))
    return [{"id": a.id, "action": a.action, "target": a.target, "details": a.details, "actor": a.actor, "ip": a.ip, "at": a.at.isoformat()}
            for a in db.scalars(stmt.limit(min(limit, 1000)))]
