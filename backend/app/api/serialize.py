"""Typed-ish response builders. Kept separate from models so the API contract is explicit."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as M
from ..engine.common import CONFIDENCE_NOTE


def iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def incident_brief(i: M.Incident) -> dict[str, Any]:
    return {"id": i.id, "title": i.title, "investigation_id": i.investigation_id, "source_type": i.source_type, "category": i.category,
            "detected_category": i.detected_category, "claimed_org": i.claimed_org, "observed_at": iso(i.observed_at), "submitted_at": iso(i.submitted_at),
            "status": i.status, "severity": i.severity, "confidence_level": i.confidence_level, "confidence_score": i.confidence_score,
            "completeness_level": i.completeness_level, "completeness_score": i.completeness_score, "summary": i.summary, "is_synthetic": i.is_synthetic,
            "indicator_count": len(i.indicators), "evidence_count": len(i.evidence), "related_count": (i.analysis or {}).get("related_count", 0),
            "language": i.dna.fingerprint["language"]["primary"] if i.dna else None}


def evidence(e: M.Evidence) -> dict[str, Any]:
    meta = dict(e.meta or {})
    return {"id": e.id, "incident_id": e.incident_id, "kind": e.kind, "filename": e.filename, "mime": e.mime, "size": e.size, "sha256": e.sha256,
            "extracted_text": e.extracted_text, "meta": meta, "perceptual_hash": e.perceptual_hash, "has_file": bool(e.stored_path or e.content_bytes), "created_at": iso(e.created_at)}


def indicator(i: M.Indicator) -> dict[str, Any]:
    return {"id": i.id, "incident_id": i.incident_id, "evidence_id": i.evidence_id, "type": i.type, "value": i.value, "details": i.details, "created_at": iso(i.created_at)}


def dna(d: M.IncidentDNA | None) -> dict[str, Any] | None:
    if d is None:
        return None
    return {"incident_id": d.incident_id, "schema_version": d.schema_version, "fingerprint": d.fingerprint, "attribute_confidence": d.attribute_confidence,
            "unknowns": d.unknowns, "semantic_terms": d.semantic_terms, "created_at": iso(d.created_at)}


def relationship(r: M.Relationship) -> dict[str, Any]:
    return {"id": r.id, "source_id": r.source_id, "target_id": r.target_id, "rel_type": r.rel_type, "nature": r.nature, "confidence_score": r.confidence_score,
            "confidence_level": r.confidence_level, "features": r.features, "supporting": r.supporting, "contradicting": r.contradicting, "explanation": r.explanation,
            "verification_status": r.verification_status, "coincidence": r.coincidence, "history": r.history, "source_incidents": [r.source_id, r.target_id],
            "is_synthetic": r.is_synthetic, "created_at": iso(r.created_at), "updated_at": iso(r.updated_at), "confidence_note": CONFIDENCE_NOTE}


def hypothesis(h: M.Hypothesis) -> dict[str, Any]:
    return {"id": h.id, "investigation_id": h.investigation_id, "kind": h.kind, "incident_ids": h.incident_ids, "relationship_id": h.relationship_id, "statement": h.statement,
            "stages": h.stages, "confidence_score": h.confidence_score, "confidence_level": h.confidence_level, "conclusion": h.conclusion, "status": h.status,
            "review_status": h.review_status, "history": h.history, "is_synthetic": h.is_synthetic, "created_at": iso(h.created_at), "updated_at": iso(h.updated_at)}


def contradiction(c: M.Contradiction) -> dict[str, Any]:
    return {"id": c.id, "investigation_id": c.investigation_id, "type": c.ctype, "incident_ids": c.incident_ids, "hypothesis_id": c.hypothesis_id, "claim_a": c.claim_a,
            "claim_b": c.claim_b, "evidence": c.evidence, "significance": c.significance, "status": c.status, "resolution": c.resolution, "is_synthetic": c.is_synthetic,
            "created_at": iso(c.created_at), "updated_at": iso(c.updated_at)}


def gap(g: M.EvidenceGap) -> dict[str, Any]:
    return {"id": g.id, "investigation_id": g.investigation_id, "incident_ids": g.incident_ids, "title": g.title, "why_it_matters": g.why_it_matters, "resolves": g.resolves,
            "priority": g.priority, "priority_score": g.priority_score, "priority_reason": g.priority_reason, "next_safe_step": g.next_safe_step, "status": g.status,
            "outcome": g.outcome, "note": g.note, "is_synthetic": g.is_synthetic, "created_at": iso(g.created_at)}


def investigation(db: Session, v: M.Investigation, full: bool = False) -> dict[str, Any]:
    out = {"id": v.id, "title": v.title, "summary": v.summary, "status": v.status, "is_synthetic": v.is_synthetic, "severity": v.severity,
           "confidence_level": v.confidence_level, "confidence_score": v.confidence_score, "completeness_level": v.completeness_level,
           "completeness_score": v.completeness_score, "conclusion": v.conclusion, "incident_count": len(v.incidents), "created_at": iso(v.created_at), "updated_at": iso(v.updated_at)}
    if full:
        ids = {i.id for i in v.incidents}
        out["incidents"] = [incident_brief(i) for i in v.incidents]
        hyps = [h for h in db.scalars(select(M.Hypothesis)) if set(h.incident_ids) & ids]
        out["hypotheses"] = [hypothesis(h) for h in hyps if h.kind != "classification"]
        out["counts"] = {
            "relationships": sum(1 for r in db.scalars(select(M.Relationship)) if {r.source_id, r.target_id} & ids),
            "contradictions": sum(1 for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids),
            "open_gaps": sum(1 for g in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "open")) if set(g.incident_ids) & ids),
            "reports": db.query(M.Report).filter(M.Report.investigation_id == v.id).count(),
        }
    return out


def epistemic(db: Session, i: M.Incident) -> dict[str, Any]:
    """The eight categories every conclusion must distinguish."""
    h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.subject_key == f"cls:{i.id}"))
    st = h.stages if h else {}
    a = i.analysis or {}
    rel_h = [x for x in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind != "classification")) if i.id in x.incident_ids and x.status != "superseded"]
    cons = [c for c in db.scalars(select(M.Contradiction)) if i.id in c.incident_ids]
    gaps = [g for g in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "open").order_by(M.EvidenceGap.priority_score.desc())) if i.id in g.incident_ids]
    ai = a.get("ai_interpretations") or {}
    return {
        "observed": [s for s in st.get("observation", []) if s["kind"] == "observed"] + [{"kind": "observed", "text": f"Indicator: {x.value} ({x.type.replace('_', ' ')})", "refs": [{"type": "indicator", "id": str(x.id), "label": x.value}]} for x in i.indicators],
        "derived": [s for s in st.get("supporting", []) + st.get("observation", []) if s["kind"] == "derived"],
        "interpretations": st.get("interpretation", []) + [{"kind": "interpretation", "text": t, "refs": [], "source": "LLM"} for t in ai.get("interpretations", [])],
        "hypotheses": ([{"kind": "hypothesis", "text": h.statement, "refs": [{"type": "hypothesis", "id": h.id, "label": h.id}]}] if h else []) +
                      [{"kind": "hypothesis", "text": x.statement, "refs": [{"type": "hypothesis", "id": x.id, "label": x.id}]} for x in rel_h],
        "unknowns": [{"kind": "unknown", "text": u["reason"], "attribute": u["attribute"], "refs": []} for u in (i.dna.unknowns if i.dna else [])],
        "contradicting": st.get("contradicting", []) + [{"kind": "contradiction", "text": f"{c.claim_a['text']} ↔ {c.claim_b['text']}", "refs": [{"type": "contradiction", "id": c.id, "label": c.id}]} for c in cons],
        "confidence": {"level": i.confidence_level, "score": i.confidence_score, "factors": st.get("confidence", {}).get("factors", {}), "note": CONFIDENCE_NOTE,
                       "initial": st.get("confidence", {}).get("initial"), "initial_level": st.get("confidence", {}).get("initial_level")},
        "verification": [{"kind": "verification", "text": f"{g.title} — {g.next_safe_step}", "refs": [{"type": "gap", "id": g.id, "label": g.id}], "priority": g.priority} for g in gaps[:5]],
        "ai_alternatives": ai.get("alternative_explanations", []),
    }


def incident_full(db: Session, i: M.Incident) -> dict[str, Any]:
    out = incident_brief(i)
    a = i.analysis or {}
    rels = list(db.scalars(select(M.Relationship).where(or_(M.Relationship.source_id == i.id, M.Relationship.target_id == i.id))))
    h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.subject_key == f"cls:{i.id}"))
    out.update({
        "description": i.description, "notes": i.notes, "content_text": i.content_text, "reporter_alias": i.reporter_alias,
        "analysis": {k: a.get(k) for k in ("category", "category_why", "severity", "completeness", "recommended_actions", "urls", "ai_interpretations", "ai_status", "related_count")},
        "lingua": a.get("lingua"), "privacy": i.privacy, "confidence_history": i.confidence_history, "impact_assumptions": i.impact_assumptions,
        "evidence": [evidence(e) for e in i.evidence], "indicators": [indicator(x) for x in i.indicators], "dna": dna(i.dna),
        "classification": hypothesis(h) if h else None, "relationships": [relationship(r) for r in rels],
        "epistemic": epistemic(db, i), "analysis_mode": i.analysis_mode, "updated_at": iso(i.updated_at),
    })
    return out
