"""Privacy-preserving community intelligence.

* Anonymous or pseudonymous reporting; reporter identity is never stored or exposed.
* Personal information is masked before storage; only analytical indicators are kept.
* Duplicate detection, moderation, retention limits and token-based self-deletion.
* Aggregates only show indicators seen in at least K independent approved reports (k-anonymity style).
"""
from __future__ import annotations

import hashlib
import secrets
from collections import Counter
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M
from ..clock import now
from ..engine import indicators as indmod, lingua, privacy
from ..engine.similarity import TextIndex
from . import pipeline

K_THRESHOLD = 2
MIN_LEN, MAX_LEN = 15, 5000


class CommunityError(ValueError):
    pass


def preview(text: str, settings: dict[str, Any]) -> dict[str, Any]:
    dets = privacy.detect(text, {**settings, "mask_phone_numbers": True, "mask_personal_emails": True, "mask_names": True})
    return {"detections": [{k: v for k, v in d.items() if k not in ("start", "end")} for d in dets], "masked": privacy.apply(text, dets)}


def submit(db: Session, text: str, mode: str = "anonymous", pseudonym: str = "", category: str = "unknown", claimed_org: str = "",
           retention_days: int = 90, decisions: dict[str, bool] | None = None) -> dict[str, Any]:
    text = (text or "").strip()
    if len(text) < MIN_LEN:
        raise CommunityError(f"Report text must be at least {MIN_LEN} characters.")
    if len(text) > MAX_LEN:
        raise CommunityError(f"Report text must be under {MAX_LEN} characters.")
    if text.count("http") > 10:
        raise CommunityError("Too many links in one report (abuse prevention).")
    if mode not in ("anonymous", "pseudonymous"):
        raise CommunityError("mode must be anonymous or pseudonymous")
    if mode == "pseudonymous" and not pseudonym.strip():
        raise CommunityError("Choose a pseudonym, or report anonymously.")
    retention_days = max(7, min(365, int(retention_days)))
    dets = privacy.detect(text, {"mask_phone_numbers": True, "mask_personal_emails": True, "mask_names": True, "mask_financial_numbers": True})
    decisions = decisions or {}
    masked = privacy.apply(text, dets, decisions)
    applied = [d for d in dets if decisions.get(d["id"], d["mask"])]
    found, _ = indmod.extract(masked, privacy.preserved_indicators(applied), pipeline.references_payload(db), [claimed_org] if claimed_org else [])
    analytical = [{"type": f["type"], "value": f["value"], "normalized": f["normalized"]} for f in found if f["type"] in ("domain", "url", "phone_hash", "email_hash", "wallet", "email")]
    lang = lingua.detect_language(masked)
    existing = list(db.scalars(select(M.CommunityReport).where(M.CommunityReport.status != "deleted")))
    dup_of, dup_sim = None, 0.0
    if existing:
        idx = TextIndex({"new": masked, **{r.id: r.masked_text for r in existing}})
        for r in existing:
            sim = idx.cosine("new", r.id)
            if sim > dup_sim:
                dup_sim, dup_of = sim, r.id
    token = secrets.token_urlsafe(16)
    t = now()
    row = M.CommunityReport(id=M.next_id(db, "CR"), alias_mode=mode, pseudonym=pseudonym.strip()[:64] if mode == "pseudonymous" else "",
                            deletion_token_hash=hashlib.sha256(token.encode()).hexdigest(), masked_text=masked, indicators=analytical,
                            category=category[:48], claimed_org=claimed_org[:160], language=lang["language"],
                            status="duplicate" if dup_sim >= 0.85 else "pending_review", duplicate_of=dup_of if dup_sim >= 0.85 else None,
                            similarity_to_duplicate=round(dup_sim, 2) if dup_sim >= 0.85 else 0.0, retention_days=retention_days,
                            expires_at=t + timedelta(days=retention_days), is_synthetic=pipeline.is_synthetic(), created_at=t)
    db.add(row)
    db.add(M.AuditEvent(action="community_report_submitted", target=row.id, details={"mode": mode, "status": row.status}, actor="community", at=t))
    db.flush()
    return {"id": row.id, "status": row.status, "duplicate_of": row.duplicate_of, "deletion_token": token,
            "masked_text": masked, "indicators": analytical, "retention_days": retention_days,
            "note": "Keep the deletion token: it is the only way to delete this report, because OMNIS does not store who submitted it."}


def moderate(db: Session, rid: str, action: str, note: str = "") -> M.CommunityReport:
    r = db.get(M.CommunityReport, rid)
    if r is None:
        raise KeyError(rid)
    if action not in ("approve", "reject", "duplicate", "pending_review"):
        raise CommunityError("action must be approve | reject | duplicate | pending_review")
    r.status = {"approve": "approved", "reject": "rejected", "duplicate": "duplicate", "pending_review": "pending_review"}[action]
    r.moderation_note = note[:500]
    db.add(M.AuditEvent(action="community_report_moderated", target=rid, details={"action": action}, at=now()))
    return r


def delete_with_token(db: Session, rid: str, token: str) -> None:
    r = db.get(M.CommunityReport, rid)
    if r is None or not token or hashlib.sha256(token.encode()).hexdigest() != r.deletion_token_hash:
        raise CommunityError("Report not found or deletion token invalid.")
    db.delete(r)
    db.add(M.AuditEvent(action="community_report_deleted_by_reporter", target=rid, details={}, actor="community", at=now()))


def purge_expired(db: Session) -> int:
    n = 0
    for r in db.scalars(select(M.CommunityReport).where(M.CommunityReport.expires_at.is_not(None))):
        if r.expires_at and r.expires_at < now():
            db.delete(r)
            n += 1
    if n:
        db.add(M.AuditEvent(action="community_retention_purge", target="", details={"deleted": n}, at=now()))
    return n


def public_view(r: M.CommunityReport) -> dict[str, Any]:
    """What other users may see. Never includes reporter identity or deletion token hash."""
    return {"id": r.id, "reporter": "Anonymous" if r.alias_mode == "anonymous" else f"Pseudonym: {r.pseudonym}", "masked_text": r.masked_text,
            "indicators": [{"type": i["type"], "value": i["value"]} for i in r.indicators], "category": r.category, "claimed_org": r.claimed_org,
            "language": r.language, "status": r.status, "duplicate_of": r.duplicate_of, "similarity_to_duplicate": r.similarity_to_duplicate,
            "moderation_note": r.moderation_note, "retention_days": r.retention_days, "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            "linked_incident_id": r.linked_incident_id, "is_synthetic": r.is_synthetic, "created_at": r.created_at.isoformat()}


def aggregate(db: Session) -> dict[str, Any]:
    rows = [r for r in db.scalars(select(M.CommunityReport)) if r.status in ("approved", "pending_review", "duplicate")]
    approved = [r for r in rows if r.status == "approved"]
    ind_counter: Counter = Counter()
    ind_label: dict[str, dict[str, str]] = {}
    for r in approved:
        for i in {f"{x['type']}:{x['normalized']}": x for x in r.indicators}.values():
            k = f"{i['type']}:{i['normalized']}"
            ind_counter[k] += 1
            ind_label[k] = {"type": i["type"], "value": i["value"]}
    incidents = {f"{i.type}:{i.normalized}": i.incident_id for i in db.scalars(select(M.Indicator))}
    shared = [{**ind_label[k], "reports": n, "matches_incident": incidents.get(k)} for k, n in ind_counter.most_common() if n >= K_THRESHOLD]
    suppressed = sum(1 for k, n in ind_counter.items() if n < K_THRESHOLD)
    by_day = Counter(r.created_at.date().isoformat() for r in rows)
    return {
        "total": len(rows), "approved": len(approved), "pending": sum(1 for r in rows if r.status == "pending_review"),
        "duplicates": sum(1 for r in rows if r.status == "duplicate"),
        "by_category": Counter(r.category for r in rows).most_common(), "by_org": Counter(r.claimed_org or "unspecified" for r in rows).most_common(),
        "by_language": Counter(r.language for r in rows).most_common(), "by_day": sorted(by_day.items()),
        "shared_indicators": shared, "k_threshold": K_THRESHOLD, "suppressed_indicators": suppressed,
        "privacy_note": f"Indicators are only shown when at least {K_THRESHOLD} independent approved reports contain them. Reporter identities are never displayed.",
    }


def convert_to_incident(db: Session, rid: str) -> dict[str, Any]:
    from . import intake
    r = db.get(M.CommunityReport, rid)
    if r is None:
        raise KeyError(rid)
    if r.status != "approved":
        raise CommunityError("Only approved reports can be promoted to incidents.")
    from ..seed import default_org_id
    st = intake.stage([], text=r.masked_text, settings={})
    res = intake.commit(db, st["token"], {"title": f"Community report {r.id}", "description": "Promoted from privacy-masked community report.",
                                          "category": r.category, "claimed_org": r.claimed_org, "source_type": "community", "reporter_alias": "community",
                                          "consent": r.consent, "_user": {"triage": True, "reporter_user_id": r.reporter_user_id, "org_id": default_org_id(db)}})
    r.linked_incident_id = res["incident_id"]
    return res


def seed_sample(db: Session, incident_ids: list[str]) -> None:
    samples = [
        ("anonymous", "", "Got an SMS saying my KVU portal will be suspended in 24 hours, link was kvu-student-verify[.]example/login. Didn't click.", "phishing", "Kestrel Valley University", "approve"),
        ("pseudonymous", "hostel-rep", "Someone called from +44 7700 900461 saying they were the hostel warden and asked for my student ID number.", "callback_scam", "Kestrel Valley University", "approve"),
        ("anonymous", "", "SMS: KVU portal will be suspended within 24 hours, verify at kvu-student-verify[.]example/login", "phishing", "Kestrel Valley University", None),
        ("anonymous", "", "Hostel office SMS asked me to call +44 7700 900461 tonight or lose my room. Hi Rahul Verma, it said.", "callback_scam", "Kestrel Valley University", "approve"),
        ("pseudonymous", "night-owl", "Email claiming my parcel from SwiftCrate is held, link to swiftcrate-redelivery[.]example", "delivery_scam", "SwiftCrate", None),
    ]
    for mode, alias, text, cat, org, action in samples:
        res = submit(db, text, mode, alias, cat, org, 90)
        if action and res["status"] != "duplicate":
            moderate(db, res["id"], action, "Approved by sample moderator (SAMPLE).")
