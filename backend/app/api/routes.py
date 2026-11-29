"""OMNIS X REST API. Interactive docs at /api/docs (OpenAPI)."""
from __future__ import annotations

import io
import json
import shutil
import zipfile
from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import config, models as M
from ..clock import now
from ..db import get_db, reset_db
from ..engine import coincidence, dna as dnamod, doppelganger, impact, indicators as indmod, lingua, llm, mutation, nexus, privacy, sentinel, veritas
from ..engine.similarity import TextIndex, dna_similarity
from ..services import analytics, assistant, chronos, cloud_memory, community, graph, intake, pipeline, reports, sample
from .. import auth as A
from ..access import (VERIFY_ROLES, WRITE_ROLES, Ctx, check_read_inc, check_read_inv, check_write_inc, check_write_inv, get_ctx, redact,
                      require_official, require_roles, require_user, restricted_info)
from . import serialize as S

OFFICIAL = Depends(require_official)
WRITER = Depends(require_roles("analyst", "investigator", "supervisor"))

router = APIRouter(prefix="/api")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def _get(db: Session, model: Any, key: str) -> Any:
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, f"{model.__name__} {key} not found")
    return row


# ------------------------------------------------------------------ system
@router.get("/system/status")
def system_status(db: Session = Depends(get_db), ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    from ..engine import spectra, url_intel
    from ..services import mailer
    ocr = spectra.tesseract_status()
    qr = spectra.qr_status()
    return {
        "version": config.APP_VERSION, "time": now().isoformat(), "database": "sqlite" if config.DATABASE_URL.startswith("sqlite") else "postgresql",
        "ephemeral_db": config.EPHEMERAL_SQLITE,
        "cloud_memory": {"enabled": cloud_memory.enabled(), "suspended": cloud_memory.is_suspended(), "provider": "vercel_blob" if cloud_memory.enabled() else ("sql" if not config.EPHEMERAL_SQLITE else "ephemeral")},
        "email": mailer.status(),
        "auth": "demo" if config.DEMO_ACCOUNTS else "accounts", "ai": llm.status(), "ocr": ocr, "qr": qr, "role": ctx.role,
        "embeddings": {"mode": "sentence-embeddings" if config.EMBEDDINGS_MODEL else "tf-idf", "note": "Semantic similarity uses TF-IDF with generic-phrase down-weighting unless an embedding model is configured."},
        "url_reputation": url_intel.status(),
        "counts": {"incidents": len(ctx.inc_ids), "investigations": len(ctx.inv_ids),
                   "relationships": sum(1 for r in db.scalars(select(M.Relationship)) if r.source_id in ctx.inc_ids and r.target_id in ctx.inc_ids),
                   "synthetic_incidents": sum(1 for i in db.scalars(select(M.Incident).where(M.Incident.is_synthetic.is_(True))) if i.id in ctx.inc_ids)},
        "settings": {"tutorial_completed": M.get_setting(db, "tutorial_completed")},
    }


class SettingsPatch(BaseModel):
    values: dict[str, Any]


ALLOWED_SETTINGS = set(M.DEFAULT_SETTINGS)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"settings": M.all_settings(db), "ai": llm.status(), "limits": {"max_upload_mb": config.MAX_UPLOAD_BYTES // (1024 * 1024), "max_files": config.MAX_FILES_PER_INCIDENT}}


@router.patch("/settings")
def patch_settings(body: SettingsPatch, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    bad = set(body.values) - ALLOWED_SETTINGS
    if bad:
        raise HTTPException(400, f"Unknown settings: {', '.join(sorted(bad))}")
    if set(body.values) - {"theme", "tutorial_completed", "tutorial_progress"} and ctx.role not in ("supervisor", "admin"):
        raise HTTPException(403, "Only supervisors and admins can change system settings.")
    for k, v in body.values.items():
        M.set_setting(db, k, v)
    db.add(M.AuditEvent(action="settings_changed", details={"keys": sorted(body.values)}, at=now()))
    _commit(db)
    return {"settings": M.all_settings(db)}


def _my_notifications(db: Session, ctx: Ctx) -> list[M.Notification]:
    out = []
    for n_ in db.scalars(select(M.Notification).order_by(M.Notification.id.desc()).limit(400)):
        if n_.user_id is not None:
            if n_.user_id == ctx.user.id:
                out.append(n_)
        elif ctx.official and ctx.role != "admin" and (n_.investigation_id is None or n_.investigation_id in ctx.inv_ids):
            out.append(n_)
    return out


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), limit: int = 30, ctx: Ctx = Depends(require_user)) -> dict[str, Any]:
    if ctx.role == "admin":
        from ..services import cloud_memory
        cloud_memory.sync_state(db)
    mine = _my_notifications(db, ctx)
    rows = mine[:min(limit, 100)]
    unread = sum(1 for n_ in mine if not n_.read)
    return {"unread": unread, "items": [{"id": n.id, "title": n.title, "body": n.body, "level": n.level, "link": n.link, "read": n.read, "created_at": S.iso(n.created_at)} for n in rows]}


@router.post("/notifications/read")
def notifications_read(db: Session = Depends(get_db), ctx: Ctx = Depends(require_user)) -> dict[str, Any]:
    for n in _my_notifications(db, ctx):
        if n.user_id == ctx.user.id or n.user_id is None:
            n.read = True
    _commit(db)
    return {"ok": True}


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200), db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    like = f"%{q.strip()}%"
    out: list[dict[str, Any]] = []
    for i in db.scalars(select(M.Incident).where(or_(M.Incident.id.ilike(like), M.Incident.title.ilike(like), M.Incident.description.ilike(like), M.Incident.content_text.ilike(like))).limit(10)):
        out.append({"type": "incident", "id": i.id, "label": f"{i.id} · {i.title}", "hint": i.severity})
    for ind in db.scalars(select(M.Indicator).where(or_(M.Indicator.value.ilike(like), M.Indicator.normalized.ilike(like))).limit(10)):
        out.append({"type": "indicator", "id": ind.incident_id, "label": f"{ind.value}", "hint": f"{ind.type} in {ind.incident_id}"})
    for h in db.scalars(select(M.Hypothesis).where(or_(M.Hypothesis.id.ilike(like), M.Hypothesis.statement.ilike(like))).limit(6)):
        out.append({"type": "hypothesis", "id": h.id, "label": f"{h.id} · {h.statement[:80]}", "hint": h.confidence_level})
    for r in db.scalars(select(M.Relationship).where(or_(M.Relationship.id.ilike(like), M.Relationship.explanation.ilike(like))).limit(6)):
        out.append({"type": "relationship", "id": r.id, "label": f"{r.id} · {r.source_id} ↔ {r.target_id}", "hint": r.confidence_level})
    for c in db.scalars(select(M.Contradiction).where(M.Contradiction.id.ilike(like)).limit(5)):
        out.append({"type": "contradiction", "id": c.id, "label": f"{c.id} · {c.ctype}", "hint": c.status})
    for g in db.scalars(select(M.EvidenceGap).where(or_(M.EvidenceGap.id.ilike(like), M.EvidenceGap.title.ilike(like))).limit(5)):
        out.append({"type": "gap", "id": g.id, "label": f"{g.id} · {g.title[:80]}", "hint": g.priority})
    for v in db.scalars(select(M.Investigation).where(or_(M.Investigation.id.ilike(like), M.Investigation.title.ilike(like))).limit(5)):
        out.append({"type": "investigation", "id": v.id, "label": f"{v.id} · {v.title}", "hint": v.status})
    for e in db.scalars(select(M.Evidence).where(or_(M.Evidence.id.ilike(like), M.Evidence.filename.ilike(like))).limit(5)):
        out.append({"type": "evidence", "id": e.id, "label": f"{e.id} · {e.filename or e.kind}", "hint": e.incident_id})
    # need-to-know: matches in cases the user cannot see collapse into one "restricted match" entry per case
    visible, restricted = [], {}
    for r in out:
        inc = r["id"] if r["type"] in ("incident", "indicator") else (r["hint"] if r["type"] == "evidence" else None)
        inv_ok = True
        if r["type"] == "investigation":
            inv_ok = r["id"] in ctx.inv_ids
        elif r["type"] in ("hypothesis", "relationship", "contradiction", "gap"):
            obj = db.get({"hypothesis": M.Hypothesis, "relationship": M.Relationship, "contradiction": M.Contradiction, "gap": M.EvidenceGap}[r["type"]], r["id"])
            ids = obj.incident_ids if hasattr(obj, "incident_ids") else [obj.source_id, obj.target_id]
            inv_ok = all(i in ctx.inc_ids for i in ids)
            inc = next((i for i in ids if i not in ctx.inc_ids), None)
        if inc and inc not in ctx.inc_ids:
            inv_ok = False
        if inv_ok:
            visible.append(redact(r, ctx))
        else:
            info = restricted_info(db, inc) if inc else {"investigation_id": r["id"], "team": None}
            key = info.get("investigation_id") or "triage"
            restricted.setdefault(key, {"type": "restricted", "id": key, "label": f"Match in {key}{' — ' + info['team'] if info.get('team') else ''} (restricted)", "hint": "request access"})
    return {"query": q, "results": visible + list(restricted.values())}


@router.get("/audit")
def audit(db: Session = Depends(get_db), limit: int = 100, ctx: Ctx = Depends(require_roles("admin", "auditor"))) -> list[dict[str, Any]]:
    return [{"id": a.id, "action": a.action, "target": a.target, "details": a.details, "actor": a.actor, "at": S.iso(a.at)}
            for a in db.scalars(select(M.AuditEvent).order_by(M.AuditEvent.id.desc()).limit(min(limit, 500)))]


# ------------------------------------------------------------------ demo & data management
@router.post("/demo/load")
def demo_load(db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("supervisor", "admin"))) -> dict[str, Any]:
    res = sample.load(db, ctx.user)
    db.add(M.AuditEvent(action="sample_loaded", target=res["investigation_id"], at=now()))
    pipeline.notify(db, "Sample investigation loaded", "Synthetic data: fictional incidents analysed by the real pipeline.", "info", f"/lab?inv={res['investigation_id']}", investigation_id=res["investigation_id"])
    _commit(db)
    return res


@router.post("/demo/reset")
def demo_reset(db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("supervisor", "admin"))) -> dict[str, Any]:
    counts = sample.remove(db)
    db.add(M.AuditEvent(action="sample_removed", details=counts, at=now()))
    _commit(db)
    return {"removed": counts}


@router.get("/data/export")
def data_export(db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("admin"))) -> Response:
    tables = {}
    for model in (M.Investigation, M.Incident, M.Evidence, M.Indicator, M.IncidentDNA, M.Relationship, M.Hypothesis, M.Contradiction, M.EvidenceGap,
                  M.TimelineEvent, M.Report, M.ReferenceIdentity, M.Review, M.AuditEvent):
        cols = [c.name for c in model.__table__.columns]
        tables[model.__tablename__] = [{c: (getattr(r, c).isoformat() if isinstance(getattr(r, c), datetime) else getattr(r, c)) for c in cols} for r in db.scalars(select(model))]
    tables["community_reports"] = [community.public_view(r) for r in db.scalars(select(M.CommunityReport))]
    db.add(M.AuditEvent(action="data_exported", at=now()))
    _commit(db)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("omnis-export.json", json.dumps({"exported_at": now().isoformat(), "version": config.APP_VERSION, "tables": tables}, default=str, indent=1))
        z.writestr("README.txt", "OMNIS X data export. Personal data was masked at intake; phone numbers and free-mail addresses appear only as salted hashes.\n")
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=omnis-export.zip"})


class ConfirmBody(BaseModel):
    confirm: str


@router.post("/data/delete-all")
def data_delete_all(body: ConfirmBody, db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("admin"))) -> dict[str, Any]:
    if body.confirm != "DELETE ALL DATA":
        raise HTTPException(400, "Type 'DELETE ALL DATA' to confirm.")
    db.close()
    reset_db()
    shutil.rmtree(config.EVIDENCE_DIR, ignore_errors=True)
    config.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    cloud_memory.clear_all_evidence()
    return {"ok": True}


# ------------------------------------------------------------------ playground (non-persistent; used by the Academy)
class PlaygroundBody(BaseModel):
    text: str = Field(..., max_length=5000)
    claimed_org: str = ""


def _ephemeral(db: Session, text: str, claimed_org: str, iid: str) -> dict[str, Any]:
    refs = pipeline.references_payload(db)
    dets = privacy.detect(text, M.all_settings(db))
    masked = privacy.apply(text, dets)
    found, urls = indmod.extract(masked, privacy.preserved_indicators(dets), refs, [claimed_org] if claimed_org else [])
    L = lingua.analyze(masked, claimed_org, refs)
    cat, why = dnamod.detect_category(L, urls, any(u["official_match"] for u in urls))
    d = dnamod.build({"observed_at": None, "submitted_at": None, "source_type": "manual", "category": "unknown"}, L, urls, [], found, cat)
    ind = [{"id": n, **f} for n, f in enumerate(found)]
    ctx = {"id": iid, "fingerprint": d["fingerprint"], "indicators": ind, "observed_at": None, "submitted_at": None, "legit": cat == "likely_legitimate_notice",
           "unknowns": d["unknowns"], "text": masked, "evidence_ids": [], "image_evidence_ids": [], "source_type": "manual", "investigation_id": None}
    cls = veritas.classify_incident(ctx, L, urls, [], cat, why, refs)
    return {"ctx": ctx, "masked": masked, "privacy": [{k: v for k, v in x.items() if k not in ("start", "end", "original")} for x in dets], "lingua": {k: v for k, v in L.items() if k != "normalized"},
            "urls": urls, "dna": d, "category": cat, "classification": cls, "indicators": found,
            "severity": veritas.assess_severity(L, urls, cat, 0, len(masked))}


@router.post("/playground/analyze")
def playground_analyze(body: PlaygroundBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = _ephemeral(db, body.text, body.claimed_org, "SAMPLE-A")
    r.pop("ctx")
    r["note"] = "Ephemeral analysis — nothing was stored."
    return r


class CompareBody(BaseModel):
    a: str = Field(..., max_length=5000)
    b: str = Field(..., max_length=5000)


@router.post("/playground/compare")
def playground_compare(body: CompareBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    ea, eb = _ephemeral(db, body.a, "", "Message A"), _ephemeral(db, body.b, "", "Message B")
    ca, cb = ea["ctx"], eb["ctx"]
    idx = TextIndex({ca["id"]: ca["text"], cb["id"]: cb["text"]})
    stats = nexus.corpus_stats([ca, cb])
    pf = nexus.pair_features(ca, cb, idx, stats)
    contras = coincidence.pair_contradictions(ca, cb, pf["features"])
    alts = coincidence.alternatives(ca, cb, pf["features"], pf["text"], pf["dna"])
    return {"assessment": coincidence.assess(ca, cb, pf, contras, alts), "decision": nexus.decide(pf["features"]),
            "score": nexus.score(pf["features"], contras, alts), "dna": pf["dna"], "note": "Ephemeral comparison — nothing was stored."}


# ------------------------------------------------------------------ investigations
class InvestigationIn(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    summary: str = ""


@router.get("/investigations")
def list_investigations(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    out = []
    for v in db.scalars(select(M.Investigation).order_by(M.Investigation.updated_at.desc())):
        if v.id in ctx.inv_ids:
            team = db.get(M.Team, v.team_id) if v.team_id else None
            out.append({**S.investigation(db, v), "team": team.name if team else None, "priority": v.priority, "writable": v.id in ctx.write_inv_ids})
    return out


@router.get("/triage")
def triage_queue(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    """Unassigned incidents (citizen and community submissions) awaiting triage into an investigation."""
    rows = [i for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id.is_(None)).order_by(M.Incident.submitted_at.desc())) if i.id in ctx.inc_ids]
    return [{**S.incident_brief(i), "consent": i.consent, "has_reporter_account": bool(i.reporter_user_id)} for i in rows]


@router.post("/investigations")
def create_investigation(body: InvestigationIn, db: Session = Depends(get_db), ctx: Ctx = WRITER) -> dict[str, Any]:
    v = M.Investigation(id=M.next_id(db, "INV"), title=body.title.strip(), summary=body.summary.strip(), created_at=now(), updated_at=now(),
                        owner_id=ctx.user.id, team_id=ctx.user.team_id, org_id=ctx.user.org_id)
    db.add(v)
    db.flush()
    pipeline.event(db, "status_changed", f"Investigation {v.id} opened", investigation_id=v.id, description=v.title)
    _commit(db)
    return S.investigation(db, v)


@router.get("/investigations/{inv_id}")
def get_investigation(inv_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    v = check_read_inv(db, ctx, inv_id)
    return redact({**S.investigation(db, v, full=True), "writable": v.id in ctx.write_inv_ids}, ctx)


class InvestigationPatch(BaseModel):
    title: Optional[str] = None
    status: Optional[Literal["open", "in_progress", "closed"]] = None
    summary: Optional[str] = None


@router.patch("/investigations/{inv_id}")
def patch_investigation(inv_id: str, body: InvestigationPatch, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    v = check_write_inv(db, ctx, inv_id)
    if body.status == "closed" and ctx.role == "analyst":
        raise HTTPException(403, "Analysts cannot close cases.")
    if body.status and body.status != v.status:
        pipeline.event(db, "status_changed", f"{v.id} status {v.status} → {body.status}", actor="ANALYST", investigation_id=v.id)
        v.status = body.status
    if body.title:
        v.title = body.title[:200]
    if body.summary is not None:
        v.summary = body.summary[:5000]
    _commit(db)
    return S.investigation(db, v)


@router.get("/investigations/{inv_id}/uncertainty")
def investigation_uncertainty(inv_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    v = check_read_inv(db, ctx, inv_id)
    camps = [h for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "campaign")) if set(h.incident_ids) & {i.id for i in v.incidents}]
    hist = []
    for h in camps:
        hist += [{**x, "hypothesis": h.id} for x in h.history]
    for i in v.incidents:
        hist += [{**x, "incident": i.id, "stage": "incident"} for x in (i.confidence_history or [])]
    hist.sort(key=lambda x: x["at"])
    return redact({"severity": {"level": v.severity, "explanation": SEVERITY_TEXT.get(v.severity, "")},
            "confidence": {"level": v.confidence_level, "score": v.confidence_score, "explanation": CONF_TEXT.get(v.confidence_level, ""), "note": veritas.CONFIDENCE_NOTE},
            "completeness": {"level": v.completeness_level, "score": v.completeness_score, "explanation": COMP_TEXT.get(v.completeness_level, "")},
            "history": hist, "incidents": [S.incident_brief(i) for i in v.incidents]}, ctx)


SEVERITY_TEXT = {"critical": "Could cause severe, widespread or irreversible harm if real.", "high": "Could cause significant harm such as account takeover or financial loss.",
                 "medium": "Could cause moderate harm; requires interaction and some deception.", "low": "Limited potential harm.", "informational": "No meaningful harm potential identified.",
                 "unassessed": "Not enough information to assess potential seriousness."}
CONF_TEXT = {"very_low": "Evidence does not meaningfully support the assessment.", "low": "Some supporting evidence, but weak, generic or contradicted.",
             "moderate": "Evidence is consistent with the assessment but does not establish it; alternatives remain plausible.",
             "high": "Multiple independent observations support the assessment; human verification still recommended.",
             "very_high": "Strong, independent and verified evidence supports the assessment."}
COMP_TEXT = {"early_stage": "Most applicable checks have not been performed.", "partial": "Some applicable checks done; important evidence not yet examined.",
             "substantial": "Most applicable checks done; some gaps remain.", "extensive": "Nearly all applicable evidence has been examined."}


# ------------------------------------------------------------------ incidents & intake
@router.get("/incidents")
def list_incidents(db: Session = Depends(get_db), q: str = "", severity: str = "", status: str = "", category: str = "", investigation_id: str = "",
                   source_type: str = "", sort: str = "-submitted_at", page: int = 1, page_size: int = Query(50, le=200), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    stmt = select(M.Incident).where(M.Incident.id.in_(list(ctx.inc_ids) or ["-"]))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(M.Incident.id.ilike(like), M.Incident.title.ilike(like), M.Incident.content_text.ilike(like), M.Incident.claimed_org.ilike(like)))
    for col, val in ((M.Incident.severity, severity), (M.Incident.status, status), (M.Incident.detected_category, category), (M.Incident.investigation_id, investigation_id), (M.Incident.source_type, source_type)):
        if val:
            stmt = stmt.where(col.in_(val.split(",")))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    col = getattr(M.Incident, sort.lstrip("-"), M.Incident.submitted_at)
    stmt = stmt.order_by(col.desc() if sort.startswith("-") else col.asc()).offset((max(page, 1) - 1) * page_size).limit(page_size)
    return {"total": total, "page": page, "page_size": page_size, "items": [S.incident_brief(i) for i in db.scalars(stmt)]}


@router.get("/incidents/{inc_id}")
def get_incident(inc_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    i = check_read_inc(db, ctx, inc_id)
    out = S.incident_full(db, i)
    reporter = db.get(M.User, i.reporter_user_id) if i.reporter_user_id else None
    out["consent"] = i.consent
    out["reporter"] = (None if not reporter else {"account": True, "contactable": i.consent == "contact_ok",
                       "name": reporter.display_name if i.consent in ("investigators_only", "contact_ok") else "Anonymous (identity withheld by reporter's choice)"})
    out["writable"] = ctx.can_write_inc(i.id)
    out["relationships"] = [r for r in out["relationships"]]
    _custody(db, i.evidence, "view", ctx)
    db.commit()
    return redact(out, ctx)


def _custody(db: Session, evidence: list[M.Evidence], action: str, ctx: Ctx, integrity: dict[str, tuple[str, str]] | None = None) -> None:
    """Chain-of-custody log. Views are de-duplicated per user/evidence for 10 minutes."""
    from datetime import timedelta
    for e in evidence:
        if action == "view":
            recent = db.scalar(select(M.CustodyEvent).where(M.CustodyEvent.evidence_id == e.id, M.CustodyEvent.user == ctx.handle, M.CustodyEvent.action == "view",
                                                            M.CustodyEvent.at > A.utcnow() - timedelta(minutes=10)))
            if recent:
                continue
        exp, act = (integrity or {}).get(e.id, (e.stored_sha256 or e.sha256, ""))
        status = "n/a" if not act else ("ok" if act == exp else "mismatch")
        db.add(M.CustodyEvent(evidence_id=e.id, incident_id=e.incident_id, user=ctx.handle, action=action, sha256_expected=exp or "", sha256_actual=act,
                              integrity=status, ip=A.current_ip.get(), at=A.utcnow()))


class IncidentPatch(BaseModel):
    investigation_id: Optional[str] = None
    title: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[Literal["analyzed", "under_review", "closed"]] = None
    impact_assumptions: Optional[dict[str, Any]] = None


@router.patch("/incidents/{inc_id}")
def patch_incident(inc_id: str, body: IncidentPatch, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    i = check_write_inc(db, ctx, inc_id)
    if body.investigation_id and body.investigation_id != i.investigation_id:
        target = check_write_inv(db, ctx, body.investigation_id)
        old = i.investigation_id
        i.investigation_id = target.id
        pipeline.event(db, "status_changed", f"{i.id} linked to case {target.id}", actor="ANALYST", investigation_id=target.id, incident_id=i.id,
                       description=f"Moved from {old or 'triage queue'}.", why="Triage places each report in the investigation that owns it.")
        if i.reporter_user_id:
            pipeline.notify(db, "Your report is linked to a case", f"Report {i.id} is now part of an active investigation.", "info", "/my", user_id=i.reporter_user_id)
        db.flush()
        pipeline.recompute_investigation(db, target.id)
        if old:
            pipeline.recompute_investigation(db, old)
    if body.status and body.status != i.status:
        pipeline.event(db, "status_changed", f"{i.id} status {i.status} → {body.status}", actor="ANALYST", investigation_id=i.investigation_id, incident_id=i.id)
        i.status = body.status
    if body.title:
        i.title = body.title[:200]
    if body.notes is not None:
        i.notes = body.notes[:5000]
    if body.impact_assumptions is not None:
        i.impact_assumptions = body.impact_assumptions
    _commit(db)
    return S.incident_brief(i)


@router.delete("/incidents/{inc_id}")
def delete_incident(inc_id: str, confirm: str = "", db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("investigator", "supervisor"))) -> dict[str, Any]:
    i = check_write_inc(db, ctx, inc_id)
    if confirm != inc_id:
        raise HTTPException(400, "Pass ?confirm=<incident id> to delete.")
    for r in db.scalars(select(M.Relationship).where(or_(M.Relationship.source_id == inc_id, M.Relationship.target_id == inc_id))):
        db.delete(r)
    for model in (M.Hypothesis, M.Contradiction, M.EvidenceGap):
        for r in db.scalars(select(model)):
            if inc_id in (r.incident_ids or []):
                db.delete(r)
    inv = i.investigation_id
    db.delete(i)
    A.audit(db, "incident_deleted", inc_id, {})
    db.flush()
    shutil.rmtree(config.EVIDENCE_DIR / inc_id, ignore_errors=True)
    cloud_memory.delete_evidence_prefix(inc_id)
    pipeline.reevaluate(db, reason=f"Incident {inc_id} deleted")
    if inv:
        pipeline.recompute_investigation(db, inv)
    _commit(db)
    return {"deleted": inc_id}


async def _read_files(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    out = []
    for f in files or []:
        data = await f.read(config.MAX_UPLOAD_BYTES + 1)
        out.append((f.filename or "upload", data))
    return out


@router.post("/intake/stage")
async def intake_stage(text: str = Form(""), url: str = Form(""), files: list[UploadFile] = File(default=[]), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return intake.stage(await _read_files(files), text=text, url=url, settings=M.all_settings(db), db=db)
    except (intake.IntakeError, ValueError) as exc:
        raise HTTPException(400, str(exc))


class MaskPreview(BaseModel):
    token: str
    decisions: dict[str, bool] = {}


@router.post("/intake/preview-mask")
def intake_preview_mask(body: MaskPreview, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return {"items": intake.preview_masked(body.token, body.decisions, db=db)}
    except intake.IntakeError as exc:
        raise HTTPException(400, str(exc))


class CommitBody(BaseModel):
    token: str
    decisions: dict[str, bool] = {}
    title: str = Field("", max_length=200)
    description: str = Field("", max_length=5000)
    category: str = "unknown"
    claimed_org: str = ""
    source_type: str = "manual"
    observed_at: Optional[str] = None
    notes: str = ""
    investigation_id: Optional[str] = None
    investigation_title: Optional[str] = None


@router.post("/intake/commit")
def intake_commit(body: CommitBody, db: Session = Depends(get_db), ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    details = body.model_dump(exclude={"token", "decisions"})
    official_writer = ctx.official and ctx.role in WRITE_ROLES
    if ctx.official and not official_writer:
        raise HTTPException(403, "Your role is read-only; incidents are submitted by analysts, investigators and supervisors.")
    if official_writer:
        if body.investigation_id:
            check_write_inv(db, ctx, body.investigation_id)
        details["_user"] = {"id": ctx.user.id, "team_id": ctx.user.team_id, "org_id": ctx.user.org_id}
    else:
        from ..seed import default_org_id
        details["investigation_id"] = None
        details["_user"] = {"triage": True, "reporter_user_id": ctx.user.id if ctx.user else None, "org_id": default_org_id(db)}
        if ctx.user is None:
            details["consent"] = "anonymous"
    try:
        res = intake.commit(db, body.token, details, body.decisions)
    except intake.IntakeError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    _commit(db)
    inc = db.get(M.Incident, res["incident_id"])
    if not official_writer:
        # citizens and anonymous reporters get a receipt and safety guidance — never analysis details
        return {"incident_id": inc.id, "reference": inc.id, "status": "received", "tracked": ctx.user is not None, "consent": inc.consent,
                "recommended_actions": (inc.analysis or {}).get("recommended_actions", []), "safety_guidance": SAFETY_GUIDANCE}
    res["incident"] = S.incident_full(db, inc)
    return res


SAFETY_GUIDANCE = [
    {"title": "If you paid money or shared an OTP, card or bank details", "steps": ["Call India's national cybercrime helpline 1930 immediately — fast reporting improves the chance of stopping the money.",
                                                                                     "Report at cybercrime.gov.in.", "Call your bank on the number printed on your card or passbook and ask them to block the card or account."]},
    {"title": "If you entered a password", "steps": ["Change it now through the official website or app (type the address yourself — don't use the link in the message).",
                                                      "Use a different password everywhere you reused it.", "Turn on two-step verification."]},
    {"title": "If you only received the message", "steps": ["Don't click links, scan QR codes or call numbers in it.", "Block the sender and delete the message after reporting."]},
]


@router.post("/incidents/{inc_id}/evidence")
async def add_evidence(inc_id: str, text: str = Form(""), url: str = Form(""), files: list[UploadFile] = File(default=[]), db: Session = Depends(get_db),
                       ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    i = check_write_inc(db, ctx, inc_id)
    before = (i.confidence_level, i.completeness_level)
    try:
        st = intake.stage(await _read_files(files), text=text, url=url, settings=M.all_settings(db), db=db)
        if not st["items"]:
            raise intake.IntakeError("No evidence supplied.")
        res = intake.commit(db, st["token"], {}, None, incident_id=inc_id)
    except (intake.IntakeError, ValueError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    _commit(db)
    i = db.get(M.Incident, inc_id)
    return {**res, "before": {"confidence": before[0], "completeness": before[1]}, "after": {"confidence": i.confidence_level, "completeness": i.completeness_level}}


# ------------------------------------------------------------------ evidence vault
@router.get("/evidence")
def list_evidence(db: Session = Depends(get_db), incident_id: str = "", kind: str = "", investigation_id: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    stmt = select(M.Evidence).where(M.Evidence.incident_id.in_(list(ctx.inc_ids) or ["-"])).order_by(M.Evidence.created_at.desc())
    if incident_id:
        stmt = stmt.where(M.Evidence.incident_id == incident_id)
    if kind:
        stmt = stmt.where(M.Evidence.kind.in_(kind.split(",")))
    rows = list(db.scalars(stmt))
    if investigation_id:
        ids = {i.id for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))}
        rows = [r for r in rows if r.incident_id in ids]
    out = []
    for e in rows:
        d = S.evidence(e)
        d["extracted_text"] = d["extracted_text"][:400]
        d["indicators"] = [S.indicator(x) for x in db.scalars(select(M.Indicator).where(M.Indicator.evidence_id == e.id))]
        d["is_synthetic"] = e.incident.is_synthetic
        out.append(d)
    return out


@router.get("/evidence/{ev_id}")
def get_evidence(ev_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    e = _get(db, M.Evidence, ev_id)
    check_read_inc(db, ctx, e.incident_id)
    _custody(db, [e], "view", ctx)
    db.commit()
    d = S.evidence(e)
    d["indicators"] = [S.indicator(x) for x in db.scalars(select(M.Indicator).where(M.Indicator.evidence_id == e.id))]
    return d


@router.get("/evidence/{ev_id}/file")
def evidence_file(ev_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> Response:
    e = _get(db, M.Evidence, ev_id)
    check_read_inc(db, ctx, e.incident_id)
    if not e.stored_path and e.content_bytes is None:
        raise HTTPException(404, "No stored file for this evidence item.")
    data = e.content_bytes
    if data is None and e.stored_path:
        path = (config.EVIDENCE_DIR / e.stored_path).resolve()
        if config.EVIDENCE_DIR.resolve() not in path.parents:  # path-traversal guard
            raise HTTPException(404, "File not found.")
        data = cloud_memory.load_evidence(e.stored_path)
    if data is None:
        raise HTTPException(404, "File not found.")
    from ..engine.common import sha256_bytes
    actual = sha256_bytes(data)
    if not e.stored_sha256:
        e.stored_sha256 = actual  # first access of a legacy record establishes the baseline
    _custody(db, [e], "download", ctx, {e.id: (e.stored_sha256, actual)})
    if actual != e.stored_sha256:
        A.audit(db, "evidence_integrity_mismatch", e.id, {"expected": e.stored_sha256, "actual": actual})
    db.commit()
    headers_extra = {"X-OMNIS-Integrity": "ok" if actual == e.stored_sha256 else "MISMATCH"}
    if e.mime == "image/png":  # sanitized, re-encoded copy — safe to display inline
        return Response(data, media_type="image/png", headers={"Cache-Control": "private, no-store", **headers_extra})
    return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{e.id}-{e.filename or "evidence"}"', **headers_extra})


@router.get("/incidents/{inc_id}/custody")
def incident_custody(inc_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    check_read_inc(db, ctx, inc_id)
    return [{"id": c.id, "evidence_id": c.evidence_id, "user": c.user, "action": c.action, "sha256_expected": c.sha256_expected, "sha256_actual": c.sha256_actual,
             "integrity": c.integrity, "ip": c.ip, "at": c.at.isoformat()} for c in db.scalars(select(M.CustodyEvent).where(M.CustodyEvent.incident_id == inc_id).order_by(M.CustodyEvent.id.desc()))]


# ------------------------------------------------------------------ DNA
@router.get("/dna/{inc_id}")
def get_dna(inc_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    i = check_read_inc(db, ctx, inc_id)
    return {"incident": S.incident_brief(i), "dna": S.dna(i.dna)}


def _incidents_for(db: Session, ids: str, investigation_id: str, ctx: Ctx | None = None) -> list[M.Incident]:
    if ids:
        rows = [db.get(M.Incident, x.strip()) for x in ids.split(",") if x.strip()]
        rows = [r for r in rows if r and r.dna and (ctx is None or r.id in ctx.inc_ids)]
    else:
        stmt = select(M.Incident).order_by(M.Incident.id)
        if investigation_id:
            stmt = stmt.where(M.Incident.investigation_id == investigation_id)
        rows = [r for r in db.scalars(stmt) if r.dna and (ctx is None or r.id in ctx.inc_ids)]
    return rows


@router.get("/dna-compare")
def dna_compare(ids: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    rows = _incidents_for(db, ids, "", ctx)
    if len(rows) < 2:
        raise HTTPException(400, "Provide at least two analysed incident ids.")
    pairs = []
    for x in range(len(rows)):
        for y in range(x + 1, len(rows)):
            pairs.append({"a": rows[x].id, "b": rows[y].id, **dna_similarity(rows[x].dna.fingerprint, rows[y].dna.fingerprint)})
    return {"incidents": [{"incident": S.incident_brief(r), "dna": S.dna(r.dna)} for r in rows], "pairs": pairs,
            "caution": "Similar DNA does not prove common origin; see the Coincidence Detector for a challenge of any pair."}


@router.get("/dna-matrix")
def dna_matrix(ids: str = "", investigation_id: str = "", db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    rows = _incidents_for(db, ids, investigation_id, ctx)[:40]
    rels = {(r.source_id, r.target_id): r for r in db.scalars(select(M.Relationship))}
    matrix = []
    for a in rows:
        line = []
        for b in rows:
            if a.id == b.id:
                line.append({"overall": 1.0, "intent": 1.0, "self": True})
                continue
            s = dna_similarity(a.dna.fingerprint, b.dna.fingerprint)
            r = rels.get(tuple(sorted([a.id, b.id])))
            line.append({"overall": s["overall"], "intent": s["intent"], "coverage": s["coverage"], "relationship": r.id if r else None,
                         "rel_status": r.verification_status if r else None, "rel_nature": r.nature if r else None})
        matrix.append(line)
    return {"ids": [r.id for r in rows], "titles": {r.id: r.title for r in rows}, "matrix": matrix}


@router.get("/mutation")
def mutation_track(ids: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    rows = _incidents_for(db, ids, "", ctx)
    if len(rows) < 2:
        raise HTTPException(400, "Select at least two variants.")
    rels = {(r.source_id, r.target_id): S.relationship(r) for r in db.scalars(select(M.Relationship))}
    variants = [{"id": r.id, "title": r.title, "observed_at": S.iso(r.observed_at), "submitted_at": S.iso(r.submitted_at), "fingerprint": r.dna.fingerprint,
                 "attribute_confidence": r.dna.attribute_confidence} for r in rows]
    return redact(mutation.track(variants, rels), ctx)


# ------------------------------------------------------------------ graph, relationships, hypotheses, reviews
@router.get("/graph")
def get_graph(db: Session = Depends(get_db), investigation_id: str = "", min_confidence: str = "very_low", include_rejected: bool = False,
              node_types: str = "", include_urls: bool = False, ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    nt = set(node_types.split(",")) if node_types else None
    if investigation_id:
        check_read_inv(db, ctx, investigation_id)
    return redact(graph.build(db, investigation_id or None, min_confidence, include_rejected, nt, include_urls, ctx=ctx), ctx)


@router.get("/relationships")
def list_relationships(db: Session = Depends(get_db), incident_id: str = "", status: str = "", investigation_id: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    rows = [r for r in db.scalars(select(M.Relationship).order_by(M.Relationship.created_at.desc())) if r.source_id in ctx.inc_ids or r.target_id in ctx.inc_ids]
    if incident_id:
        rows = [r for r in rows if incident_id in (r.source_id, r.target_id)]
    if status:
        rows = [r for r in rows if r.verification_status in status.split(",")]
    if investigation_id:
        ids = {i.id for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))}
        rows = [r for r in rows if {r.source_id, r.target_id} & ids]
    return redact([S.relationship(r) for r in rows], ctx)


@router.get("/relationships/{rel_id}")
def get_relationship(rel_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    r = _get(db, M.Relationship, rel_id)
    if r.source_id not in ctx.inc_ids and r.target_id not in ctx.inc_ids:
        raise HTTPException(403, detail=restricted_info(db, r.source_id))
    h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.relationship_id == r.id))
    hidden = [x for x in (r.source_id, r.target_id) if x not in ctx.inc_ids]
    return redact({**S.relationship(r), "hypothesis": S.hypothesis(h) if h else None, "restricted_side": restricted_info(db, hidden[0]) if hidden else None,
                   "incidents": [S.incident_brief(db.get(M.Incident, x)) for x in (r.source_id, r.target_id) if x in ctx.inc_ids]}, ctx)


@router.get("/hypotheses")
def list_hypotheses(db: Session = Depends(get_db), kind: str = "", investigation_id: str = "", status: str = "", incident_id: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    stmt = select(M.Hypothesis).order_by(M.Hypothesis.updated_at.desc())
    if kind:
        stmt = stmt.where(M.Hypothesis.kind.in_(kind.split(",")))
    rows = list(db.scalars(stmt))
    if investigation_id:
        ids = {i.id for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))}
        rows = [h for h in rows if set(h.incident_ids) & ids]
    if status:
        rows = [h for h in rows if h.status in status.split(",")]
    if incident_id:
        rows = [h for h in rows if incident_id in h.incident_ids]
    rows = [h for h in rows if set(h.incident_ids) & ctx.inc_ids]
    return redact([S.hypothesis(h) for h in rows], ctx)


@router.get("/hypotheses/{hid}")
def get_hypothesis(hid: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    h = _get(db, M.Hypothesis, hid)
    if not set(h.incident_ids) & ctx.inc_ids:
        raise HTTPException(403, detail=restricted_info(db, h.incident_ids[0]))
    reviews = [{"decision": r.decision, "reasoning": r.reasoning, "reviewer": r.reviewer, "at": S.iso(r.created_at)} for r in db.scalars(select(M.Review).where(M.Review.target_id.in_([h.id, h.relationship_id or ""])))]
    return redact({**S.hypothesis(h), "reviews": reviews, "writable": all(ctx.can_write_inc(x) for x in h.incident_ids),
                   "incidents": [S.incident_brief(i) for i in (db.get(M.Incident, x) for x in h.incident_ids) if i and i.id in ctx.inc_ids]}, ctx)


class ReviewBody(BaseModel):
    target_type: Literal["hypothesis", "relationship", "contradiction", "gap"]
    target_id: str
    decision: str
    reasoning: str = Field("", max_length=2000)


def _target_incidents(db: Session, ttype: str, tid: str) -> list[str]:
    model = {"hypothesis": M.Hypothesis, "relationship": M.Relationship, "contradiction": M.Contradiction, "gap": M.EvidenceGap}[ttype]
    obj = db.get(model, tid)
    if obj is None:
        raise HTTPException(404, f"{ttype} {tid} not found")
    return [obj.source_id, obj.target_id] if ttype == "relationship" else list(obj.incident_ids)


@router.post("/reviews")
def post_review(body: ReviewBody, db: Session = Depends(get_db), ctx: Ctx = WRITER) -> dict[str, Any]:
    incs = _target_incidents(db, body.target_type, body.target_id)
    blocked = [i for i in incs if not ctx.can_write_inc(i)]
    if blocked and all(i not in ctx.inc_ids for i in incs):
        raise HTTPException(403, detail=restricted_info(db, blocked[0]))
    if blocked and body.target_type in ("hypothesis", "relationship"):
        raise HTTPException(403, "This item involves a case you cannot edit. Ask that case's team to review it.")
    if body.decision == "verify" and ctx.role not in VERIFY_ROLES:
        raise HTTPException(403, "Only investigators and supervisors can verify.")
    try:
        res = pipeline.review(db, body.target_type, body.target_id, body.decision, body.reasoning.strip(), ctx.handle)
    except KeyError:
        db.rollback()
        raise HTTPException(404, f"{body.target_type} {body.target_id} not found")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    _commit(db)
    return res


@router.get("/reviews")
def list_reviews(db: Session = Depends(get_db), target_id: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    stmt = select(M.Review).order_by(M.Review.created_at.desc())
    if target_id:
        stmt = stmt.where(M.Review.target_id == target_id)
    return [{"id": r.id, "target_type": r.target_type, "target_id": r.target_id, "decision": r.decision, "reasoning": r.reasoning, "reviewer": r.reviewer,
             "is_synthetic": r.is_synthetic, "at": S.iso(r.created_at)} for r in db.scalars(stmt)]


# ------------------------------------------------------------------ coincidence
@router.get("/coincidence")
def coincidence_pair(a: str, b: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    ia, ib = check_read_inc(db, ctx, a), check_read_inc(db, ctx, b)
    if not ia.dna or not ib.dna:
        raise HTTPException(400, "Both incidents must be analysed.")
    incs = [i for i in db.scalars(select(M.Incident)) if i.dna]
    ctxs = {i.id: pipeline.ctx_of(i) for i in incs}
    idx = TextIndex({k: c["text"] for k, c in ctxs.items()})
    stats = nexus.corpus_stats(list(ctxs.values()))
    ca, cb = ctxs[a], ctxs[b]
    pf = nexus.pair_features(ca, cb, idx, stats)
    contras = coincidence.pair_contradictions(ca, cb, pf["features"])
    alts = coincidence.alternatives(ca, cb, pf["features"], pf["text"], pf["dna"])
    x, y = sorted([a, b])
    rel = db.scalar(select(M.Relationship).where(M.Relationship.source_id == x, M.Relationship.target_id == y))
    return {"assessment": coincidence.assess(ca, cb, pf, contras, alts), "decision": nexus.decide(pf["features"]), "features": pf["features"],
            "score": nexus.score(pf["features"], contras, alts), "relationship": S.relationship(rel) if rel else None,
            "incidents": [S.incident_brief(ia), S.incident_brief(ib)]}


@router.get("/coincidence/candidates")
def coincidence_candidates(db: Session = Depends(get_db), investigation_id: str = "", ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ctx.inc_ids and r.target_id in ctx.inc_ids]
    supp = {k: v for k, v in (M.get_setting(db, "nexus_suppressed") or {}).items() if all(x in ctx.inc_ids for x in v["pair"])}
    if investigation_id:
        ids = {i.id for i in db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))}
        rels = [r for r in rels if {r.source_id, r.target_id} & ids]
        supp = {k: v for k, v in supp.items() if set(v["pair"]) & ids}
    return {"relationships": [{"id": r.id, "pair": [r.source_id, r.target_id], "assessment": (r.coincidence or {}).get("assessment"),
                               "assessment_label": (r.coincidence or {}).get("assessment_label"), "confidence_level": r.confidence_level, "nature": r.nature,
                               "verification_status": r.verification_status} for r in rels],
            "suppressed": sorted(supp.values(), key=lambda v: v["pair"])}


# ------------------------------------------------------------------ gaps & contradictions
@router.get("/gaps")
def list_gaps(db: Session = Depends(get_db), investigation_id: str = "", incident_id: str = "", status: str = "", priority: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    rows = [g for g in db.scalars(select(M.EvidenceGap).order_by(M.EvidenceGap.priority_score.desc())) if set(g.incident_ids) & ctx.inc_ids]
    if investigation_id:
        rows = [g for g in rows if g.investigation_id == investigation_id]
    if incident_id:
        rows = [g for g in rows if incident_id in g.incident_ids]
    if status:
        rows = [g for g in rows if g.status in status.split(",")]
    if priority:
        rows = [g for g in rows if g.priority in priority.split(",")]
    return redact([S.gap(g) for g in rows], ctx)


@router.get("/gaps/dashboard")
def gaps_dashboard(investigation_id: str = "", incident_id: str = "", db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    incs = [db.get(M.Incident, incident_id)] if incident_id else list(db.scalars(select(M.Incident).where(M.Incident.investigation_id == investigation_id))) if investigation_id else list(db.scalars(select(M.Incident)))
    incs = [i for i in incs if i and i.id in ctx.inc_ids]
    ids = {i.id for i in incs}
    know, suspect, unknown = [], [], []
    for i in incs:
        for x in i.indicators[:6]:
            know.append({"text": f"{i.id} contains {x.type.replace('_', ' ')} {x.value}", "refs": [{"type": "incident", "id": i.id, "label": i.id}], "kind": "observed"})
        for u in (i.dna.unknowns if i.dna else []):
            unknown.append({"text": f"{i.id}: {u['reason']}", "attribute": u["attribute"], "refs": [{"type": "incident", "id": i.id, "label": i.id}], "kind": "unknown"})
    for r in db.scalars(select(M.Relationship).where(M.Relationship.nature == "observed")):
        if {r.source_id, r.target_id} & ids and r.verification_status != "rejected":
            know.append({"text": f"{r.source_id} and {r.target_id} share directly observed evidence ({r.id}).", "refs": [{"type": "relationship", "id": r.id, "label": r.id}], "kind": "observed"})
    for g in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "provided")):
        if set(g.incident_ids) & ids:
            know.append({"text": f"Verified by analyst: {g.title} — {g.note}", "refs": [{"type": "gap", "id": g.id, "label": g.id}], "kind": "verification"})
    for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.status != "superseded")):
        if set(h.incident_ids) & ids and h.status != "rejected":
            suspect.append({"text": h.conclusion, "id": h.id, "kind": h.kind, "confidence": h.confidence_level, "refs": [{"type": "hypothesis", "id": h.id, "label": h.id}]})
    suspect.sort(key=lambda s: ["campaign", "relationship", "classification"].index(s["kind"]))
    gaps = [S.gap(g) for g in db.scalars(select(M.EvidenceGap).order_by(M.EvidenceGap.priority_score.desc())) if set(g.incident_ids) & ids]
    cannot = [{"text": "Who operates the look-alike domains (no registration or hosting data).", "why": "No authorised infrastructure lookup has been recorded."},
              {"text": "Whether anyone was actually harmed.", "why": "No recipient interaction data has been supplied."},
              {"text": "Attribution to any specific actor.", "why": "OMNIS does not attribute without infrastructure and independent intelligence."}] if incs else []
    return redact({"know": know[:40], "suspect": suspect[:30], "unknown": unknown[:40], "missing": gaps, "cannot_establish": cannot,
            "counts": {"open": sum(1 for g in gaps if g["status"] == "open"), "high": sum(1 for g in gaps if g["status"] == "open" and g["priority"] == "high"),
                       "provided": sum(1 for g in gaps if g["status"] == "provided"), "resolved": sum(1 for g in gaps if g["status"] == "resolved")}}, ctx)


@router.get("/contradictions")
def list_contradictions(db: Session = Depends(get_db), investigation_id: str = "", status: str = "", incident_id: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    rows = [c for c in db.scalars(select(M.Contradiction).order_by(M.Contradiction.created_at.desc())) if set(c.incident_ids) & ctx.inc_ids]
    if investigation_id:
        rows = [c for c in rows if c.investigation_id == investigation_id]
    if status:
        rows = [c for c in rows if c.status in status.split(",")]
    if incident_id:
        rows = [c for c in rows if incident_id in c.incident_ids]
    return redact([S.contradiction(c) for c in rows], ctx)


@router.get("/contradictions/network")
def contradiction_network(db: Session = Depends(get_db), investigation_id: str = "", ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    rows = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ctx.inc_ids]
    if investigation_id:
        rows = [c for c in rows if c.investigation_id == investigation_id]
    nodes: dict[str, dict[str, Any]] = {}
    edges = []
    for c in rows:
        ka, kb = f"{c.id}:A", f"{c.id}:B"
        nodes[ka] = {"id": ka, "type": "claim", "label": c.claim_a["text"][:60], "source": c.claim_a["source"], "contradiction": c.id}
        nodes[kb] = {"id": kb, "type": "claim", "label": c.claim_b["text"][:60], "source": c.claim_b["source"], "contradiction": c.id}
        edges.append({"id": c.id, "source": ka, "target": kb, "kind": "conflicts", "status": c.status, "ctype": c.ctype})
        for i in c.incident_ids:
            nodes.setdefault(i, {"id": i, "type": "incident", "label": i})
            edges.append({"id": f"{c.id}-{i}", "source": i, "target": ka, "kind": "about", "status": c.status})
        if c.hypothesis_id:
            nodes.setdefault(c.hypothesis_id, {"id": c.hypothesis_id, "type": "hypothesis", "label": c.hypothesis_id})
            edges.append({"id": f"{c.id}-{c.hypothesis_id}", "source": kb, "target": c.hypothesis_id, "kind": "weakens", "status": c.status})
    return redact({"nodes": [n_ for n_ in nodes.values() if n_["type"] != "incident" or n_["id"] in ctx.inc_ids], "edges": edges}, ctx)


# ------------------------------------------------------------------ timeline / replay
def _visible_events(evs: list[dict[str, Any]], ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    for e in evs:
        if e["incident_id"]:
            if e["incident_id"] not in ctx.inc_ids:
                continue
        elif e["investigation_id"] and e["investigation_id"] not in ctx.inv_ids:
            continue
        elif not e["investigation_id"] and not ctx.inc_ids:
            continue
        out.append(e)
    return redact(out, ctx)


@router.get("/timeline")
def timeline(investigation_id: str = "", types: str = "", db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    if investigation_id:
        check_read_inv(db, ctx, investigation_id)
    evs = _visible_events(chronos.events(db, investigation_id or None, types.split(",") if types else None), ctx)
    return {"events": evs, "count": len(evs)}


@router.get("/timeline/snapshot")
def timeline_snapshot(investigation_id: str, at: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    check_read_inv(db, ctx, investigation_id)
    try:
        t = datetime.fromisoformat(at.replace("Z", ""))
    except ValueError:
        raise HTTPException(400, "at must be an ISO timestamp")
    return redact(chronos.snapshot(db, investigation_id, t), ctx)


@router.get("/replay/{inv_id}")
def replay(inv_id: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    check_read_inv(db, ctx, inv_id)
    rep_ = chronos.replay(db, inv_id)
    keep = {e["id"] for e in _visible_events(rep_["frames"], ctx)}
    rep_["frames"] = redact([f for f in rep_["frames"] if f["id"] in keep], ctx)
    return rep_


# ------------------------------------------------------------------ impact
class ImpactBody(BaseModel):
    incident_id: Optional[str] = None
    investigation_id: Optional[str] = None
    assumptions: dict[str, Any] = {}
    save: bool = False


@router.post("/impact")
def impact_sim(body: ImpactBody, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    if body.incident_id:
        targets = [check_read_inc(db, ctx, body.incident_id)]
    elif body.investigation_id:
        targets = check_read_inv(db, ctx, body.investigation_id).incidents
    else:
        raise HTTPException(400, "incident_id or investigation_id required")
    targets = [t for t in targets if t.analysis]
    if not targets:
        raise HTTPException(400, "No analysed incidents in scope.")
    sev_rank = ["critical", "high", "medium", "low", "informational", "unassessed"]
    t = min(targets, key=lambda i: sev_rank.index(i.severity) if i.severity in sev_rank else 9)
    a = t.analysis
    related = max(a.get("related_count", 0), len(targets) - 1 if body.investigation_id else 0)
    res = impact.simulate(a.get("category", ""), a.get("lingua", {}).get("sensitive_requests", []), t.severity, t.confidence_score, related,
                          [{"type": "incident", "id": x.id, "label": x.id} for x in targets[:6]], body.assumptions)
    if body.save and body.incident_id:
        t.impact_assumptions = body.assumptions
        _commit(db)
    return {**res, "basis_incident": S.incident_brief(t)}


# ------------------------------------------------------------------ references & doppelganger
class ReferenceIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    aliases: list[str] = []
    official_domains: list[str] = []
    official_emails: list[str] = []
    official_phones: list[str] = []
    brand_colors: list[str] = []
    communication_policies: list[str] = []
    visual_notes: str = ""
    source_note: str = "Manually supplied"


@router.get("/references")
def list_references(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    return [{**r, "is_synthetic": db.get(M.ReferenceIdentity, r["id"]).is_synthetic, "source_note": db.get(M.ReferenceIdentity, r["id"]).source_note} for r in pipeline.references_payload(db)]


def _reanalyse_all(db: Session, reason: str) -> None:
    for inc in db.scalars(select(M.Incident).order_by(M.Incident.id)):
        if inc.dna is None:
            continue
        preserved = [{"type": i.type, "value": i.value, "normalized": i.normalized, "details": i.details} for i in inc.indicators if i.type in ("phone_hash", "email_hash")]
        pipeline.analyze_incident(db, inc, preserved)
    pipeline.reevaluate(db, reason=reason)


@router.post("/references")
def create_reference(body: ReferenceIn, db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor", "admin"))) -> dict[str, Any]:
    if db.scalar(select(M.ReferenceIdentity).where(M.ReferenceIdentity.name == body.name.strip())):
        raise HTTPException(409, "A reference with this name exists.")
    r = M.ReferenceIdentity(id=M.next_id(db, "REF"), **{**body.model_dump(), "name": body.name.strip(),
                            "official_domains": [d.strip().lower() for d in body.official_domains if d.strip()]}, created_at=now())
    db.add(r)
    db.flush()
    _reanalyse_all(db, f"Reference identity {r.id} ({r.name}) added")
    _commit(db)
    return {"id": r.id}


@router.put("/references/{rid}")
def update_reference(rid: str, body: ReferenceIn, db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor", "admin"))) -> dict[str, Any]:
    r = _get(db, M.ReferenceIdentity, rid)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    db.flush()
    _reanalyse_all(db, f"Reference identity {r.id} updated")
    _commit(db)
    return {"id": r.id}


@router.delete("/references/{rid}")
def delete_reference(rid: str, db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor", "admin"))) -> dict[str, Any]:
    r = _get(db, M.ReferenceIdentity, rid)
    db.delete(r)
    db.flush()
    _reanalyse_all(db, f"Reference identity {rid} removed")
    _commit(db)
    return {"deleted": rid}


class DoppelBody(BaseModel):
    incident_id: str
    reference_id: str


@router.post("/doppelganger")
def doppel(body: DoppelBody, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    i = check_read_inc(db, ctx, body.incident_id)
    if not i.dna:
        raise HTTPException(400, "Incident not analysed")
    ref = next((r for r in pipeline.references_payload(db) if r["id"] == body.reference_id), None)
    if not ref:
        raise HTTPException(404, "Reference not found")
    return doppelganger.compare({"id": i.id, "fingerprint": i.dna.fingerprint, "indicators": [S.indicator(x) | {"normalized": x.normalized} for x in i.indicators]}, ref)


# ------------------------------------------------------------------ community
class CommunityIn(BaseModel):
    consent: Literal["anonymous", "investigators_only", "contact_ok"] = "anonymous"
    text: str = Field(..., max_length=5000)
    mode: Literal["anonymous", "pseudonymous"] = "anonymous"
    pseudonym: str = ""
    category: str = "unknown"
    claimed_org: str = ""
    retention_days: int = 90
    decisions: dict[str, bool] = {}


@router.post("/community/preview")
def community_preview(body: CommunityIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    return community.preview(body.text, M.all_settings(db))


@router.post("/community")
def community_submit(body: CommunityIn, db: Session = Depends(get_db), ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    try:
        res = community.submit(db, body.text, body.mode, body.pseudonym, body.category, body.claimed_org, body.retention_days, body.decisions)
    except community.CommunityError as exc:
        raise HTTPException(400, str(exc))
    if ctx.user is not None and ctx.role == "citizen":
        row = db.get(M.CommunityReport, res["id"])
        row.reporter_user_id, row.consent = ctx.user.id, body.consent
    res["safety_guidance"] = SAFETY_GUIDANCE
    _commit(db)
    return res


@router.get("/community")
def community_list(db: Session = Depends(get_db), status: str = "", ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    community.purge_expired(db)
    _commit(db)
    rows = list(db.scalars(select(M.CommunityReport).order_by(M.CommunityReport.created_at.desc())))
    if status:
        rows = [r for r in rows if r.status in status.split(",")]
    return [community.public_view(r) for r in rows]


@router.get("/community/aggregate")
def community_aggregate(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    return community.aggregate(db)


class ModerateBody(BaseModel):
    action: str
    note: str = ""


@router.post("/community/{rid}/moderate")
def community_moderate(rid: str, body: ModerateBody, db: Session = Depends(get_db), ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor", "admin"))) -> dict[str, Any]:
    try:
        r = community.moderate(db, rid, body.action, body.note)
    except KeyError:
        raise HTTPException(404, "Report not found")
    except community.CommunityError as exc:
        raise HTTPException(400, str(exc))
    _commit(db)
    return community.public_view(r)


class DeleteTokenBody(BaseModel):
    token: str


@router.post("/community/{rid}/delete")
def community_delete(rid: str, body: DeleteTokenBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        community.delete_with_token(db, rid, body.token)
    except community.CommunityError as exc:
        raise HTTPException(400, str(exc))
    _commit(db)
    return {"deleted": rid}


@router.post("/community/{rid}/promote")
def community_promote(rid: str, db: Session = Depends(get_db), ctx: Ctx = WRITER) -> dict[str, Any]:
    try:
        res = community.convert_to_incident(db, rid)
    except KeyError:
        raise HTTPException(404, "Report not found")
    except (community.CommunityError, intake.IntakeError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    _commit(db)
    return {"incident_id": res["incident_id"]}


# ------------------------------------------------------------------ reports
class ReportBody(BaseModel):
    investigation_id: str


@router.get("/reports")
def list_reports(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> list[dict[str, Any]]:
    return [{"id": r.id, "investigation_id": r.investigation_id, "title": r.title, "created_at": S.iso(r.created_at), "is_synthetic": r.is_synthetic,
             "measures": r.content.get("measures"), "sections": len(r.content.get("sections", []))} for r in db.scalars(select(M.Report).order_by(M.Report.created_at.desc()))
            if r.investigation_id in ctx.inv_ids]


@router.post("/reports")
def create_report(body: ReportBody, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    check_write_inv(db, ctx, body.investigation_id)
    try:
        r = reports.generate(db, body.investigation_id)
    except KeyError:
        raise HTTPException(404, "Investigation not found")
    _commit(db)
    return {"id": r.id}


def _report(db: Session, ctx: Ctx, rid: str) -> M.Report:
    r = _get(db, M.Report, rid)
    if r.investigation_id:
        check_read_inv(db, ctx, r.investigation_id)
    return r


@router.get("/reports/{rid}")
def get_report(rid: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    r = _report(db, ctx, rid)
    return redact({"id": r.id, "title": r.title, "investigation_id": r.investigation_id, "created_at": S.iso(r.created_at), "is_synthetic": r.is_synthetic, "content": r.content}, ctx)


@router.get("/reports/{rid}/html", response_class=HTMLResponse)
def report_html(rid: str, download: bool = False, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> HTMLResponse:
    r = _report(db, ctx, rid)
    headers = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{r.id}.html"'
    return HTMLResponse(reports.render_html(r), headers=headers)


@router.get("/reports/{rid}/pdf")
def report_pdf(rid: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> Response:
    r = _report(db, ctx, rid)
    return Response(reports.render_pdf(r), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{r.id}.pdf"'})


@router.get("/reports/{rid}/json")
def report_json(rid: str, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> Response:
    r = _report(db, ctx, rid)
    return Response(json.dumps({"id": r.id, "title": r.title, "content": r.content}, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{r.id}.json"'})


# ------------------------------------------------------------------ analytics & assistant
@router.get("/analytics")
def get_analytics(days: Optional[int] = None, investigation_id: str = "", db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    return redact(analytics.compute(db, days, investigation_id or None, allowed=ctx.inc_ids), ctx)


class AskBody(BaseModel):
    question: str = Field(..., max_length=1000)
    investigation_id: Optional[str] = None
    incident_id: Optional[str] = None


@router.post("/assistant")
def ask(body: AskBody, db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    inv_id = body.investigation_id if body.investigation_id in ctx.inv_ids else None
    inc_id = body.incident_id if body.incident_id in ctx.inc_ids else None
    import re as _re
    hidden = [h for h in _re.findall(r"\bINC-\d{4}\b", body.question.upper()) if h in ctx.hidden]
    if hidden:
        info = restricted_info(db, hidden[0])
        return {"answer": f"{hidden[0]} belongs to a case you are not assigned to ({info.get('investigation_id') or 'triage'}{' — ' + info['team'] if info.get('team') else ''}). "
                          "I can't discuss its details. You can request time-limited access with a written reason.",
                "refs": [{"type": "restricted", "id": info.get("investigation_id") or "", "label": "Request access"}], "grounding": "access-control"}
    return redact(assistant.answer(db, body.question, inv_id, inc_id, allowed=ctx.inc_ids), ctx)


@router.get("/overview")
def overview(db: Session = Depends(get_db), ctx: Ctx = OFFICIAL) -> dict[str, Any]:
    """Command Center data — all counts computed from stored records the caller may see."""
    incs = [i for i in db.scalars(select(M.Incident)) if i.id in ctx.inc_ids]
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ctx.inc_ids and r.target_id in ctx.inc_ids]
    hyps = [h for h in db.scalars(select(M.Hypothesis)) if set(h.incident_ids) <= ctx.inc_ids]
    cons = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ctx.inc_ids]
    gaps = [g for g in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "open")) if set(g.incident_ids) & ctx.inc_ids]
    latest = max((i.submitted_at for i in incs), default=now())
    from datetime import timedelta
    new = [i for i in incs if i.submitted_at >= latest - timedelta(hours=48)]
    invs = [v for v in db.scalars(select(M.Investigation)) if v.id in ctx.inv_ids]
    queue = []
    sev_w = {"critical": 5, "high": 4, "medium": 3, "low": 2, "informational": 1, "unassessed": 2}
    conf_w = {"very_low": 0.6, "low": 0.8, "moderate": 1.0, "high": 1.1, "very_high": 1.2}
    for v in invs:
        ids = {i.id for i in v.incidents}
        if not ids or v.status == "closed":
            continue
        open_q = sum(1 for g in gaps if set(g.incident_ids) & ids and g.priority == "high") + sum(1 for c in cons if set(c.incident_ids) & ids and c.status == "unresolved")
        urgency = max((1 if i.analysis and i.analysis.get("lingua", {}).get("urgency", {}).get("level") == "high" else 0) for i in v.incidents)
        score = sev_w.get(v.severity, 2) * 2 + len(ids) * 0.6 + open_q * 0.5 + urgency
        score *= conf_w.get(v.confidence_level, 1.0)
        queue.append({"investigation": S.investigation(db, v), "score": round(score, 1),
                      "factors": {"potential_impact": v.severity, "evidence_quality": v.confidence_level, "urgency": "high" if urgency else "normal",
                                  "related_reports": len(ids), "unresolved_questions": open_q}})
    triage = [i for i in incs if i.investigation_id is None]
    for i in triage[:5]:
        queue.append({"incident": S.incident_brief(i), "score": sev_w.get(i.severity, 2) * 2, "factors": {"potential_impact": i.severity, "triage": True}})
    queue.sort(key=lambda q: -q["score"])
    stream = _visible_events(chronos.events(db), ctx)[-40:][::-1]
    camps = [h for h in hyps if h.kind == "campaign" and h.status != "superseded"]
    return {
        "demo": any(i.is_synthetic for i in incs),
        "intelligence": {"total_incidents": len(incs), "new_incidents": len(new), "investigations_in_progress": sum(1 for v in invs if v.status in ("open", "in_progress")),
                         "relationships": len(rels), "awaiting_verification": sum(1 for r in rels if r.verification_status in ("supported", "unresolved", "weak", "insufficient")),
                         "confirmed_observations": sum(1 for r in rels if r.nature == "observed" and r.verification_status != "rejected"),
                         "verified_by_analyst": sum(1 for r in rels if r.verification_status in ("verified", "accepted_for_investigation")),
                         "unresolved_contradictions": sum(1 for c in cons if c.status == "unresolved"), "open_gaps": len(gaps),
                         "new_window": "48 hours before the most recent submission"},
        "threat": [{"name": s, "value": sum(1 for i in incs if i.severity == s)} for s in ["critical", "high", "medium", "low", "informational", "unassessed"]],
        "confidence": [{"name": n, "value": sum(1 for i in incs if i.confidence_level in lv)} for n, lv in (("Low", ("very_low", "low")), ("Medium", ("moderate",)), ("High", ("high", "very_high")))],
        "activity": [S.investigation(db, v) for v in sorted(invs, key=lambda v: v.updated_at, reverse=True)[:6]],
        "patterns": [{"id": h.id, "statement": h.statement, "conclusion": h.conclusion, "confidence": h.confidence_level, "members": h.incident_ids, "review_status": h.review_status} for h in camps],
        "stream": stream,
        "relationships": [S.relationship(r) for r in sorted(rels, key=lambda r: r.created_at, reverse=True)[:8]],
        "queue": queue[:8], "triage_count": len(triage),
        "pending_access_requests": sum(1 for r in db.scalars(select(M.AccessRequest).where(M.AccessRequest.status == "pending"))
                                       if ctx.role in ("supervisor", "admin") and (db.get(M.Investigation, r.investigation_id).team_id == ctx.user.team_id or ctx.role == "admin")),
    }
