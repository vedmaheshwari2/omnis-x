"""Need-to-know access control, enforced on the server for every endpoint.

* citizen       – only their own submissions (citizen endpoints)
* analyst /
  investigator  – investigations assigned to them or their team, triage queue, approved access grants
* supervisor    – all of their team's cases (+ cases shared with their organisation), triage queue
* auditor       – read-only view of every case in their organisation (+ shared), audit log
* admin         – user/team management; case content only where explicitly assigned

Anything outside the caller's scope is *redacted*: the caller learns that a match exists (case id + team),
never the details, and can request time-limited access.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import models as M
from .auth import OFFICIAL_ROLES, utcnow
from .db import get_db

WRITE_ROLES = {"analyst", "investigator", "supervisor"}
TRIAGE_ROLES = {"analyst", "investigator", "supervisor", "auditor"}
VERIFY_ROLES = {"investigator", "supervisor"}
ID_RE = re.compile(r"\b(INC|EV)-\d{4}\b")


@dataclass
class Ctx:
    user: M.User | None
    inv_ids: set[str] = field(default_factory=set)        # readable investigations
    write_inv_ids: set[str] = field(default_factory=set)  # writable investigations
    inc_ids: set[str] = field(default_factory=set)        # readable incidents
    write_inc_ids: set[str] = field(default_factory=set)
    hidden: dict[str, str] = field(default_factory=dict)  # hidden incident/evidence id -> redaction label
    hidden_inc_inv: dict[str, str | None] = field(default_factory=dict)

    @property
    def role(self) -> str:
        return self.user.role if self.user else "anonymous"

    @property
    def handle(self) -> str:
        return self.user.handle if self.user else "anonymous"

    @property
    def official(self) -> bool:
        return self.user is not None and self.user.role in OFFICIAL_ROLES

    def can_read_inc(self, inc_id: str) -> bool:
        return inc_id in self.inc_ids

    def can_write_inc(self, inc_id: str) -> bool:
        return inc_id in self.write_inc_ids


def compute(db: Session, user: M.User | None) -> Ctx:
    ctx = Ctx(user=user)
    if user is None or user.role not in OFFICIAL_ROLES:
        if user is not None:
            ctx.inc_ids = {i.id for i in db.scalars(select(M.Incident).where(M.Incident.reporter_user_id == user.id))}
        return ctx
    invs = list(db.scalars(select(M.Investigation)))
    assigned = set()
    for a in db.scalars(select(M.CaseAssignment).where(or_(M.CaseAssignment.user_id == user.id,
                                                           (M.CaseAssignment.team_id == user.team_id) if user.team_id else False))):
        assigned.add(a.investigation_id)
    shared_to_org = {s.investigation_id for s in db.scalars(select(M.CaseShare).where(M.CaseShare.org_id == (user.org_id or "-")))}
    grants = {g.investigation_id for g in db.scalars(select(M.AccessRequest).where(M.AccessRequest.user_id == user.id, M.AccessRequest.status == "approved"))
              if g.expires_at and g.expires_at > utcnow()}
    readable, writable = set(), set()
    for v in invs:
        own = v.owner_id == user.id or v.id in assigned or (user.team_id and v.team_id == user.team_id)
        if user.role in WRITE_ROLES:
            if own:
                readable.add(v.id)
                writable.add(v.id)
            elif user.role == "supervisor" and v.id in shared_to_org:
                readable.add(v.id)
                writable.add(v.id)
        elif user.role == "auditor":
            if (v.org_id is None or v.org_id == user.org_id) or v.id in shared_to_org or own:
                readable.add(v.id)
        elif user.role == "admin" and own:
            readable.add(v.id)
            writable.add(v.id)
        if v.id in grants:
            readable.add(v.id)
    ctx.inv_ids, ctx.write_inv_ids = readable, writable
    for i in db.scalars(select(M.Incident)):
        if i.investigation_id in readable:
            ctx.inc_ids.add(i.id)
            if i.investigation_id in writable:
                ctx.write_inc_ids.add(i.id)
        elif i.investigation_id is None and user.role in TRIAGE_ROLES and (i.org_id in (None, user.org_id)):
            ctx.inc_ids.add(i.id)
            if user.role in WRITE_ROLES:
                ctx.write_inc_ids.add(i.id)
        else:
            ctx.hidden_inc_inv[i.id] = i.investigation_id
    teams = {t.id: t.name for t in db.scalars(select(M.Team))}
    inv_team = {v.id: teams.get(v.team_id or "", "another team") for v in invs}
    for iid, inv in ctx.hidden_inc_inv.items():
        ctx.hidden[iid] = f"restricted · {inv or 'triage'} · {inv_team.get(inv or '', 'another team')}"
    for e in db.scalars(select(M.Evidence).where(M.Evidence.incident_id.in_(list(ctx.hidden_inc_inv)))):
        ctx.hidden[e.id] = "restricted evidence"
    return ctx


def restricted_info(db: Session, inc_id: str) -> dict[str, Any]:
    i = db.get(M.Incident, inc_id)
    inv = db.get(M.Investigation, i.investigation_id) if i and i.investigation_id else None
    team = db.get(M.Team, inv.team_id) if inv and inv.team_id else None
    return {"restricted": True, "incident_id": inc_id, "investigation_id": inv.id if inv else None, "team": team.name if team else None,
            "message": f"This item belongs to {inv.id if inv else 'another case'}{' — ' + team.name if team else ''}. You are not assigned to it. Request access to see details."}


def redact(obj: Any, ctx: Ctx) -> Any:
    """Replace every hidden incident/evidence id in strings and drop references to hidden items."""
    if not ctx.hidden:
        return obj
    if isinstance(obj, str):
        if not ID_RE.search(obj):
            return obj
        return ID_RE.sub(lambda m: f"[{ctx.hidden[m.group(0)]}]" if m.group(0) in ctx.hidden else m.group(0), obj)
    if isinstance(obj, list):
        out = []
        for x in obj:
            if isinstance(x, dict) and x.get("type") in ("incident", "evidence", "dna", "timeline") and str(x.get("id")) in ctx.hidden:
                out.append({"type": "restricted", "id": ctx.hidden_inc_inv.get(str(x.get("id"))) or "restricted", "label": ctx.hidden[str(x["id"])]})
                continue
            out.append(redact(x, ctx))
        return out
    if isinstance(obj, dict):
        return {k: redact(v, ctx) for k, v in obj.items()}
    return obj


# ---------------------------------------------------------------- FastAPI dependencies
def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    uid = getattr(request.state, "user_id", None)
    user = db.get(M.User, uid) if uid else None
    return compute(db, user)


def require_official(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if ctx.user is None:
        raise HTTPException(401, "Sign in through the investigator portal.")
    if not ctx.official:
        raise HTTPException(403, "This area is for officials only.")
    return ctx


def require_user(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if ctx.user is None:
        raise HTTPException(401, "Please sign in.")
    return ctx


def require_roles(*roles: str):
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ctx.user is None:
            raise HTTPException(401, "Please sign in.")
        if ctx.role not in roles:
            raise HTTPException(403, f"Requires role: {', '.join(roles)}.")
        return ctx
    return dep


def check_read_inc(db: Session, ctx: Ctx, inc_id: str) -> M.Incident:
    i = db.get(M.Incident, inc_id)
    if i is None:
        raise HTTPException(404, f"Incident {inc_id} not found")
    if not ctx.can_read_inc(inc_id):
        raise HTTPException(403, detail=restricted_info(db, inc_id))
    return i


def check_write_inc(db: Session, ctx: Ctx, inc_id: str) -> M.Incident:
    i = check_read_inc(db, ctx, inc_id)
    if not ctx.can_write_inc(inc_id):
        raise HTTPException(403, "Read-only access: you cannot change this incident.")
    return i


def check_read_inv(db: Session, ctx: Ctx, inv_id: str) -> M.Investigation:
    v = db.get(M.Investigation, inv_id)
    if v is None:
        raise HTTPException(404, f"Investigation {inv_id} not found")
    if inv_id not in ctx.inv_ids:
        team = db.get(M.Team, v.team_id) if v.team_id else None
        raise HTTPException(403, detail={"restricted": True, "investigation_id": inv_id, "team": team.name if team else None,
                                         "message": f"{inv_id}{' — ' + team.name if team else ''} is not assigned to you. Request access to see it."})
    return v


def check_write_inv(db: Session, ctx: Ctx, inv_id: str) -> M.Investigation:
    v = check_read_inv(db, ctx, inv_id)
    if inv_id not in ctx.write_inv_ids:
        raise HTTPException(403, "Read-only access to this investigation.")
    return v
