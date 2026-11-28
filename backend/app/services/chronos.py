"""CHRONOS — timeline reconstruction, historical snapshots ("known at this time") and replay.

Snapshots are reconstructed from timestamps and history entries: nothing discovered after the chosen
moment is shown as known at that moment.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M

WHY_TYPE = {
    "incident_submitted": "Evidence enters the record.", "evidence_ingested": "Evidence is fingerprinted and preserved.",
    "evidence_added": "New evidence can change earlier conclusions.", "ocr_performed": "Text inside images becomes analysable.",
    "indicators_extracted": "Indicators are the strongest possible links between incidents.", "dna_created": "A comparable fingerprint is created.",
    "relationship_proposed": "A possible link is proposed — as a hypothesis.", "relationship_challenged": "The proposal is tested for coincidence and contradiction.",
    "relationship_rejected": "A human rejected a proposed link.", "contradiction_discovered": "Conflicting evidence is recorded, not hidden.",
    "evidence_gap_identified": "What is missing is made explicit.", "hypothesis_challenged": "Self-challenge revises the initial assessment.",
    "hypothesis_revised": "A conclusion changed because the evidence changed.", "confidence_changed": "Confidence moved, with a recorded reason.",
    "human_review": "A human decision is recorded.", "status_changed": "Investigation state changed.", "report_generated": "A report captured the state at this point.",
    "analysis_completed": "Analysis finished for an incident.",
}


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def serialize_event(e: M.TimelineEvent) -> dict[str, Any]:
    return {"id": e.id, "investigation_id": e.investigation_id, "incident_id": e.incident_id, "type": e.event_type, "actor": e.actor, "title": e.title,
            "description": e.description, "input": e.input, "result": e.result, "why": e.why_it_matters or WHY_TYPE.get(e.event_type, ""), "refs": e.refs,
            "is_synthetic": e.is_synthetic, "user_handle": e.user_handle or "", "at": _iso(e.at)}


def events(db: Session, investigation_id: str | None = None, types: list[str] | None = None) -> list[dict[str, Any]]:
    q = select(M.TimelineEvent).order_by(M.TimelineEvent.at, M.TimelineEvent.id)
    if investigation_id:
        inc_ids = [i.id for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))]
        q = q.where((M.TimelineEvent.investigation_id == investigation_id) | (M.TimelineEvent.incident_id.in_(inc_ids)))
    if types:
        q = q.where(M.TimelineEvent.event_type.in_(types))
    return [serialize_event(e) for e in db.scalars(q)]


def _state_at(history: list[dict[str, Any]], at: datetime, key: str = "level") -> dict[str, Any] | None:
    past = [h for h in history or [] if datetime.fromisoformat(h["at"]) <= at]
    return past[-1] if past else None


def snapshot(db: Session, investigation_id: str, at: datetime) -> dict[str, Any]:
    incs = list(db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id).order_by(M.Incident.submitted_at)))
    ids = {i.id for i in incs}
    known_incs = [i for i in incs if i.submitted_at <= at]
    later_incs = [i for i in incs if i.submitted_at > at]
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ids or r.target_id in ids]
    hyps = [h for h in db.scalars(select(M.Hypothesis)) if set(h.incident_ids) & ids]
    cons = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids]
    gaps = [g for g in db.scalars(select(M.EvidenceGap)) if set(g.incident_ids) & ids]
    inds = [i for i in db.scalars(select(M.Indicator)) if i.incident_id in ids]

    def rel_view(r: M.Relationship) -> dict[str, Any]:
        st = _state_at(r.history, at)
        return {"id": r.id, "source_id": r.source_id, "target_id": r.target_id, "nature": r.nature, "status_then": st["status"] if st else None,
                "confidence_then": st.get("level") if st else None, "status_now": r.verification_status, "confidence_now": r.confidence_level}

    def hyp_view(h: M.Hypothesis) -> dict[str, Any]:
        st = _state_at(h.history, at)
        return {"id": h.id, "kind": h.kind, "statement": h.statement, "confidence_then": st["level"] if st else None, "conclusion_then": st["conclusion"] if st else None,
                "confidence_now": h.confidence_level, "conclusion_now": h.conclusion, "changed_since": bool(st and (st["level"] != h.confidence_level or st["conclusion"] != h.conclusion))}

    return {
        "at": at.isoformat(),
        "known": {
            "incidents": [{"id": i.id, "title": i.title, "submitted_at": _iso(i.submitted_at)} for i in known_incs],
            "indicators": len([i for i in inds if i.created_at <= at]),
            "relationships": [rel_view(r) for r in rels if r.created_at <= at],
            "hypotheses": [hyp_view(h) for h in hyps if h.created_at <= at],
            "contradictions": [{"id": c.id, "type": c.ctype, "claim_b": c.claim_b.get("text")} for c in cons if c.created_at <= at],
            "gaps": [{"id": g.id, "title": g.title} for g in gaps if g.created_at <= at],
        },
        "discovered_later": {
            "incidents": [{"id": i.id, "title": i.title, "submitted_at": _iso(i.submitted_at)} for i in later_incs],
            "relationships": [{"id": r.id, "source_id": r.source_id, "target_id": r.target_id, "created_at": _iso(r.created_at)} for r in rels if r.created_at > at],
            "hypotheses": [{"id": h.id, "statement": h.statement, "created_at": _iso(h.created_at)} for h in hyps if h.created_at > at],
            "contradictions": [{"id": c.id, "type": c.ctype, "created_at": _iso(c.created_at)} for c in cons if c.created_at > at],
            "gaps": [{"id": g.id, "title": g.title, "created_at": _iso(g.created_at)} for g in gaps if g.created_at > at],
        },
    }


def replay(db: Session, investigation_id: str) -> dict[str, Any]:
    evs = events(db, investigation_id)
    counts = {"incidents": 0, "evidence": 0, "relationships": 0, "contradictions": 0, "gaps": 0, "reviews": 0, "hypotheses": 0}
    frames = []
    for e in evs:
        t = e["type"]
        if t == "incident_submitted":
            counts["incidents"] += 1
        elif t in ("evidence_ingested", "evidence_added"):
            counts["evidence"] += 1
        elif t == "relationship_proposed":
            counts["relationships"] += 1
        elif t == "contradiction_discovered":
            counts["contradictions"] += 1
        elif t == "evidence_gap_identified" and "resolved" not in e["title"]:
            counts["gaps"] += 1
        elif t in ("human_review", "relationship_rejected"):
            counts["reviews"] += 1
        elif t == "hypothesis_challenged":
            counts["hypotheses"] += 1
        frames.append({**e, "state": dict(counts)})
    inv = db.get(M.Investigation, investigation_id)
    return {"investigation_id": investigation_id, "is_synthetic": bool(inv and inv.is_synthetic), "frames": frames,
            "note": "Generated from the recorded event log." + (" Sample events are synthetic: produced by the real pipeline under a simulated clock, with scripted analyst decisions." if inv and inv.is_synthetic else "")}
