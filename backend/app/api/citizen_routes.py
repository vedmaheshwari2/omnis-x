"""Citizen portal (my reports, evidence-request replies) and the investigator side of evidence requests."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth as A, models as M
from ..access import Ctx, check_read_inc, check_write_inc, require_official, require_roles, require_user
from ..db import get_db
from ..services import intake, pipeline

router = APIRouter(prefix="/api")
citizen_only = require_roles("citizen")
STAGES = ["Received", "Under review", "Linked to a case", "Closed"]


def _stages(db: Session, i: M.Incident) -> list[dict[str, Any]]:
    evs = list(db.scalars(select(M.TimelineEvent).where(M.TimelineEvent.incident_id == i.id).order_by(M.TimelineEvent.at)))
    analysed = next((e.at for e in evs if e.event_type == "analysis_completed"), None)
    linked = next((e.at for e in evs if e.event_type == "status_changed" and "linked to case" in e.title), None)
    if i.investigation_id and linked is None:
        linked = i.submitted_at
    inv = db.get(M.Investigation, i.investigation_id) if i.investigation_id else None
    closed = None
    if i.status == "closed" or (inv and inv.status == "closed"):
        closed = next((e.at for e in reversed(evs) if e.event_type == "status_changed"), None) or i.updated_at
    out = []
    for name, at in zip(STAGES, [i.submitted_at, analysed, linked, closed]):
        out.append({"name": name, "reached": at is not None, "at": at.isoformat() if at else None})
    return out


@router.get("/my/reports")
def my_reports(ctx: Ctx = Depends(citizen_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Status only — never analysis details, other reporters or analyst notes."""
    incs = list(db.scalars(select(M.Incident).where(M.Incident.reporter_user_id == ctx.user.id).order_by(M.Incident.submitted_at.desc())))
    reqs = list(db.scalars(select(M.EvidenceRequest).where(M.EvidenceRequest.reporter_user_id == ctx.user.id)))
    out = []
    for i in incs:
        st = _stages(db, i)
        current = [s["name"] for s in st if s["reached"]][-1]
        out.append({"reference": i.id, "title": i.title, "submitted_at": i.submitted_at.isoformat(), "consent": i.consent, "stage": current, "stages": st,
                    "open_requests": sum(1 for r in reqs if r.incident_id == i.id and r.status == "open"),
                    "safe_actions": (i.analysis or {}).get("recommended_actions", [])[:4]})
    community = [{"reference": r.id, "status": r.status, "submitted_at": r.created_at.isoformat(), "text": r.masked_text[:160], "consent": r.consent}
                 for r in db.scalars(select(M.CommunityReport).where(M.CommunityReport.reporter_user_id == ctx.user.id).order_by(M.CommunityReport.created_at.desc()))]
    return {"reports": out, "community_reports": community}


def _req_view(db: Session, r: M.EvidenceRequest, for_citizen: bool) -> dict[str, Any]:
    msgs = []
    for m in db.scalars(select(M.RequestMessage).where(M.RequestMessage.request_id == r.id).order_by(M.RequestMessage.id)):
        author = db.get(M.User, m.author_user_id)
        if m.author_role == "citizen":
            who = "You" if for_citizen else ("Reporter" if author is None else author.display_name)
        else:
            who = "Investigating officer" if for_citizen else (author.display_name if author else m.author_user_id)
        msgs.append({"id": m.id, "author": who, "author_role": m.author_role, "body": m.body, "evidence_ids": [] if for_citizen else m.evidence_ids,
                     "attachments": len(m.evidence_ids), "at": m.created_at.isoformat()})
    out = {"id": r.id, "reference": r.incident_id, "title": r.title, "status": r.status, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat(), "messages": msgs}
    if not for_citizen:
        req = db.get(M.User, r.requested_by)
        out.update(incident_id=r.incident_id, gap_id=r.gap_id, requested_by=req.display_name if req else r.requested_by)
    return out


@router.get("/my/requests")
def my_requests(ctx: Ctx = Depends(citizen_only), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(M.EvidenceRequest).where(M.EvidenceRequest.reporter_user_id == ctx.user.id).order_by(M.EvidenceRequest.updated_at.desc()))
    return [_req_view(db, r, True) for r in rows]


class CitizenReply(BaseModel):
    body: str = Field("", max_length=4000)
    token: Optional[str] = None
    decisions: dict[str, bool] = {}


@router.post("/my/requests/{rid}/reply")
def citizen_reply(rid: str, body: CitizenReply, ctx: Ctx = Depends(citizen_only), db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(M.EvidenceRequest, rid)
    if r is None or r.reporter_user_id != ctx.user.id:
        raise HTTPException(404, "Request not found")
    if r.status == "closed":
        raise HTTPException(400, "This request has been closed by the investigator.")
    if not body.body.strip() and not body.token:
        raise HTTPException(400, "Write a message or attach evidence.")
    evidence_ids: list[str] = []
    if body.token:
        try:
            res = intake.commit(db, body.token, {}, body.decisions, incident_id=r.incident_id)  # same staging + privacy masking + re-analysis
        except intake.IntakeError as exc:
            db.rollback()
            raise HTTPException(400, str(exc))
        evidence_ids = res["evidence_ids"]
    db.add(M.RequestMessage(request_id=r.id, author_user_id=ctx.user.id, author_role="citizen", body=body.body.strip(), evidence_ids=evidence_ids, created_at=A.utcnow()))
    inc = db.get(M.Incident, r.incident_id)
    if evidence_ids:
        r.status = "answered"
        if r.gap_id and (g := db.get(M.EvidenceGap, r.gap_id)) and g.status != "provided":
            pipeline.review(db, "gap", g.id, "provided", f"Reporter supplied {', '.join(evidence_ids)} in reply to {r.id}.", ctx.user.handle)
        pipeline.event(db, "evidence_added", f"Reporter answered evidence request {r.id}", actor="INTAKE", investigation_id=inc.investigation_id, incident_id=inc.id,
                       description=f"{len(evidence_ids)} item(s) uploaded through the citizen portal.", why="Evidence requested from the reporter closes a recorded gap.",
                       refs=[{"type": "evidence", "id": e, "label": e} for e in evidence_ids])
    r.updated_at = A.utcnow()
    pipeline.notify(db, f"Reporter replied to {r.id}", f"About {r.incident_id}" + (f" — {len(evidence_ids)} new evidence item(s)" if evidence_ids else ""),
                    "info", f"/incidents/{r.incident_id}?tab=requests", user_id=r.requested_by)
    A.audit(db, "evidence_request_reply", r.id, {"evidence": evidence_ids})
    db.commit()
    return _req_view(db, r, True)


@router.get("/safety-guidance")
def safety_guidance() -> list[dict[str, Any]]:
    from .routes import SAFETY_GUIDANCE
    return SAFETY_GUIDANCE


# ------------------------------------------------------------------ investigator side
class NewRequest(BaseModel):
    incident_id: str
    gap_id: Optional[str] = None
    message: str = Field(..., min_length=10, max_length=4000)


@router.post("/evidence-requests")
def create_request(body: NewRequest, ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor")), db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = check_write_inc(db, ctx, body.incident_id)
    if not inc.reporter_user_id:
        raise HTTPException(400, "The reporter has no account, so they cannot be contacted through the portal.")
    if inc.consent != "contact_ok":
        raise HTTPException(400, "The reporter did not consent to being contacted.")
    title = "Additional information requested"
    if body.gap_id:
        g = db.get(M.EvidenceGap, body.gap_id)
        if g is None or inc.id not in g.incident_ids:
            raise HTTPException(400, "That evidence gap does not belong to this incident.")
        title = g.title
    r = M.EvidenceRequest(id=M.next_id(db, "ER"), incident_id=inc.id, gap_id=body.gap_id, requested_by=ctx.user.id, reporter_user_id=inc.reporter_user_id,
                          title=title, status="open", created_at=A.utcnow(), updated_at=A.utcnow())
    db.add(r)
    db.flush()
    db.add(M.RequestMessage(request_id=r.id, author_user_id=ctx.user.id, author_role=ctx.role, body=body.message.strip(), created_at=A.utcnow()))
    pipeline.event(db, "evidence_gap_identified", f"Evidence requested from reporter ({r.id})", actor="ANALYST", investigation_id=inc.investigation_id, incident_id=inc.id,
                   description=title, why="The original reporter is often the only source of the missing evidence.")
    pipeline.notify(db, "An investigator asked for more information", f"About your report {inc.id}", "info", "/my", user_id=inc.reporter_user_id)
    A.audit(db, "evidence_request_created", r.id, {"incident": inc.id, "gap": body.gap_id})
    db.commit()
    return _req_view(db, r, False)


@router.get("/evidence-requests")
def list_requests(incident_id: str = "", ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = [r for r in db.scalars(select(M.EvidenceRequest).order_by(M.EvidenceRequest.updated_at.desc())) if r.incident_id in ctx.inc_ids]
    if incident_id:
        rows = [r for r in rows if r.incident_id == incident_id]
    return [_req_view(db, r, False) for r in rows]


class OfficialMessage(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


@router.post("/evidence-requests/{rid}/messages")
def official_message(rid: str, body: OfficialMessage, ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor")), db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(M.EvidenceRequest, rid)
    if r is None:
        raise HTTPException(404, "Request not found")
    check_write_inc(db, ctx, r.incident_id)
    db.add(M.RequestMessage(request_id=r.id, author_user_id=ctx.user.id, author_role=ctx.role, body=body.body.strip(), created_at=A.utcnow()))
    if r.status != "closed":
        r.status = "open"
    r.updated_at = A.utcnow()
    pipeline.notify(db, "New message from the investigating officer", f"About your report {r.incident_id}", "info", "/my", user_id=r.reporter_user_id)
    db.commit()
    return _req_view(db, r, False)


@router.post("/evidence-requests/{rid}/close")
def close_request(rid: str, ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor")), db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(M.EvidenceRequest, rid)
    if r is None:
        raise HTTPException(404, "Request not found")
    check_write_inc(db, ctx, r.incident_id)
    r.status, r.updated_at = "closed", A.utcnow()
    A.audit(db, "evidence_request_closed", r.id, {})
    db.commit()
    return _req_view(db, r, False)
