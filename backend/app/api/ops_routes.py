"""Case operations: signed prosecution package (+ verification), indicator watches, RDAP lookups,
STIX 2.1 export and abuse-report drafts. Nothing here contacts a suspicious site or sends anything."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import uuid
import zipfile
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth as A, config, models as M
from ..access import Ctx, check_read_inc, check_read_inv, check_write_inc, require_official, require_roles
from ..db import get_db
from ..engine import url_intel
from ..engine.common import sha256_bytes
from ..engine.sentinel import defang
from ..services import cloud_memory, pipeline, reports

router = APIRouter(prefix="/api")
INVESTIGATORS = require_roles("investigator", "supervisor")
NS = uuid.UUID("6f0c3c1e-9c1b-4f7e-9a51-0e1d2f3a4b5c")


def _sid(kind: str, key: str) -> str:
    return f"{kind}--{uuid.uuid5(NS, kind + ':' + key)}"


# ------------------------------------------------------------------ prosecution package
def _sign(manifest: bytes) -> dict[str, str]:
    return {"algorithm": "HMAC-SHA256", "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "signature": hmac.new(config.SIGNING_KEY, manifest, hashlib.sha256).hexdigest(), "key_id": hashlib.sha256(config.SIGNING_KEY).hexdigest()[:12]}


@router.get("/investigations/{inv_id}/package")
def prosecution_package(inv_id: str, ctx: Ctx = Depends(INVESTIGATORS), db: Session = Depends(get_db)) -> Response:
    inv = check_read_inv(db, ctx, inv_id)
    rpt = reports.generate(db, inv.id)
    db.flush()
    files: dict[str, bytes] = {f"report/{rpt.id}.pdf": reports.render_pdf(rpt), f"report/{rpt.id}.html": reports.render_html(rpt).encode()}
    ev_rows, custody_add = [], []
    for i in inv.incidents:
        for e in i.evidence:
            note = ""
            if e.stored_path:
                data = cloud_memory.load_evidence(e.stored_path) or b""
                ext = ".png" if e.mime == "image/png" else (".pdf" if e.mime == "application/pdf" else ".eml" if e.kind == "email" else ".bin")
                path = f"evidence/{i.id}/{e.id}{ext}"
                note = "Image re-encoded at intake to strip metadata; original upload hash recorded separately." if e.mime == "image/png" else "Original file as uploaded."
            else:
                data = (e.extracted_text or "").encode()
                path = f"evidence/{i.id}/{e.id}.txt"
                note = "Text evidence (privacy-masked at intake)."
            files[path] = data
            actual = sha256_bytes(data)
            ev_rows.append({"id": e.id, "incident_id": i.id, "kind": e.kind, "path": path, "original_upload_sha256": e.sha256,
                            "stored_sha256": e.stored_sha256 or actual, "package_sha256": actual, "integrity": "ok" if (not e.stored_sha256 or e.stored_sha256 == actual) else "MISMATCH", "note": note})
            custody_add.append(M.CustodyEvent(evidence_id=e.id, incident_id=i.id, user=ctx.handle, action="export", sha256_expected=e.stored_sha256 or actual, sha256_actual=actual,
                                              integrity="ok" if (not e.stored_sha256 or e.stored_sha256 == actual) else "mismatch", ip=A.current_ip.get(), at=A.utcnow()))
    for c in custody_add:
        db.add(c)
    db.flush()
    ids = {i.id for i in inv.incidents}
    custody = [{"evidence_id": c.evidence_id, "incident_id": c.incident_id, "user": c.user, "action": c.action, "sha256_expected": c.sha256_expected,
                "sha256_actual": c.sha256_actual, "integrity": c.integrity, "at": c.at.isoformat()}
               for c in db.scalars(select(M.CustodyEvent).where(M.CustodyEvent.incident_id.in_(list(ids) or ["-"])).order_by(M.CustodyEvent.id))]
    targets = {h.id for h in db.scalars(select(M.Hypothesis)) if set(h.incident_ids) & ids} | {r.id for r in db.scalars(select(M.Relationship)) if {r.source_id, r.target_id} & ids} \
        | {c.id for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids} | {g.id for g in db.scalars(select(M.EvidenceGap)) if set(g.incident_ids) & ids}
    reviews = [{"target_type": r.target_type, "target_id": r.target_id, "decision": r.decision, "reasoning": r.reasoning, "reviewer": r.reviewer, "at": r.created_at.isoformat()}
               for r in db.scalars(select(M.Review).order_by(M.Review.id)) if r.target_id in targets]
    files["custody_log.json"] = json.dumps(custody, indent=1).encode()
    files["review_history.json"] = json.dumps(reviews, indent=1).encode()
    manifest = {"package": f"PKG-{inv.id}-{A.utcnow():%Y%m%d%H%M%S}", "investigation_id": inv.id, "title": inv.title, "generated_at": A.utcnow().isoformat(),
                "generated_by": ctx.user.display_name, "synthetic": inv.is_synthetic, "evidence": ev_rows,
                "files": [{"path": p, "sha256": sha256_bytes(b), "bytes": len(b)} for p, b in sorted(files.items())],
                "note": "Verify with POST /api/packages/verify. The signature covers manifest.json; manifest.json covers every file by SHA-256."}
    mbytes = json.dumps(manifest, indent=1, sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p, b in files.items():
            z.writestr(p, b)
        z.writestr("manifest.json", mbytes)
        z.writestr("signature.json", json.dumps(_sign(mbytes), indent=1))
        z.writestr("README.txt", "OMNIS X prosecution package. Check integrity with the verify endpoint, or recompute SHA-256 of each file against manifest.json "
                                 "and the HMAC-SHA256 of manifest.json with the issuing installation's key.\nCourt use of electronic evidence may require a certificate "
                                 "under applicable law; obtain legal advice.\n")
    A.audit(db, "package_exported", inv.id, {"files": len(files), "evidence": len(ev_rows)})
    pipeline.event(db, "report_generated", f"Prosecution package exported for {inv.id}", actor="ATLAS", investigation_id=inv.id,
                   description=f"{len(ev_rows)} evidence item(s), custody log and review history; manifest signed (HMAC-SHA256).",
                   why="A signed, hash-indexed package lets others verify that nothing was altered after export.")
    db.commit()
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{manifest["package"]}.zip"'})


@router.post("/packages/verify")
async def verify_package(file: UploadFile = File(...), ctx: Ctx = Depends(require_official)) -> dict[str, Any]:
    data = await file.read(200 * 1024 * 1024)
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        mbytes = z.read("manifest.json")
        sig = json.loads(z.read("signature.json"))
    except Exception:
        raise HTTPException(400, "Not an OMNIS X package (manifest.json / signature.json missing or unreadable).")
    expected = _sign(mbytes)
    manifest = json.loads(mbytes)
    problems = []
    for f in manifest.get("files", []):
        try:
            actual = sha256_bytes(z.read(f["path"]))
        except KeyError:
            problems.append({"path": f["path"], "problem": "missing"})
            continue
        if actual != f["sha256"]:
            problems.append({"path": f["path"], "problem": "hash mismatch", "expected": f["sha256"], "actual": actual})
    sig_ok = hmac.compare_digest(sig.get("signature", ""), expected["signature"])
    return {"package": manifest.get("package"), "investigation_id": manifest.get("investigation_id"), "signature_valid": sig_ok,
            "signed_by_this_installation": sig.get("key_id") == expected["key_id"], "files_checked": len(manifest.get("files", [])),
            "files_ok": not problems, "problems": problems, "verdict": "INTACT" if (sig_ok and not problems) else "ALTERED OR NOT ISSUED HERE"}


# ------------------------------------------------------------------ indicator watches (case alerts)
class WatchBody(BaseModel):
    indicator_id: int


@router.get("/watches")
def my_watches(ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [{"id": w.id, "type": w.indicator_type, "label": w.label, "investigation_id": w.investigation_id, "created_at": w.created_at.isoformat()}
            for w in db.scalars(select(M.IndicatorWatch).where(M.IndicatorWatch.user_id == ctx.user.id))]


@router.post("/watches")
def add_watch(body: WatchBody, ctx: Ctx = Depends(require_roles("analyst", "investigator", "supervisor")), db: Session = Depends(get_db)) -> dict[str, Any]:
    ind = db.get(M.Indicator, body.indicator_id)
    if ind is None:
        raise HTTPException(404, "Indicator not found")
    inc = check_read_inc(db, ctx, ind.incident_id)
    if db.scalar(select(M.IndicatorWatch).where(M.IndicatorWatch.user_id == ctx.user.id, M.IndicatorWatch.normalized == ind.normalized, M.IndicatorWatch.indicator_type == ind.type)):
        raise HTTPException(409, "You already watch this indicator.")
    w = M.IndicatorWatch(user_id=ctx.user.id, indicator_type=ind.type, normalized=ind.normalized, label=ind.value, investigation_id=inc.investigation_id, created_at=A.utcnow())
    db.add(w)
    A.audit(db, "watch_added", ind.value[:60], {})
    db.commit()
    return {"id": w.id}


@router.delete("/watches/{wid}")
def del_watch(wid: int, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    w = db.get(M.IndicatorWatch, wid)
    if w is None or w.user_id != ctx.user.id:
        raise HTTPException(404, "Watch not found")
    db.delete(w)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ RDAP (registry lookup, never the suspicious site)
class RdapBody(BaseModel):
    incident_id: str
    domain: str = Field(..., max_length=253)


def rdap_fetch(domain: str) -> dict[str, Any]:
    import httpx
    r = httpx.get(f"https://rdap.org/domain/{domain}", timeout=8.0, follow_redirects=True, headers={"Accept": "application/rdap+json"})
    if r.status_code == 404:
        raise LookupError("The registry has no record of this domain (not registered, or already deleted).")
    r.raise_for_status()
    return r.json()


def parse_rdap(j: dict[str, Any]) -> dict[str, Any]:
    ev = {e.get("eventAction"): e.get("eventDate") for e in j.get("events", []) if isinstance(e, dict)}
    registrar, abuse = None, None
    for ent in j.get("entities", []) or []:
        if "registrar" in (ent.get("roles") or []):
            for item in (ent.get("vcardArray") or [None, []])[1]:
                if item and item[0] == "fn":
                    registrar = item[3]
            for sub in ent.get("entities", []) or []:
                if "abuse" in (sub.get("roles") or []):
                    for item in (sub.get("vcardArray") or [None, []])[1]:
                        if item and item[0] == "email":
                            abuse = item[3]
    return {"registered": ev.get("registration"), "expires": ev.get("expiration"), "last_changed": ev.get("last changed"), "registrar": registrar,
            "registrar_abuse_email": abuse, "status": j.get("status", []), "nameservers": [n.get("ldhName") for n in j.get("nameservers", []) or [] if isinstance(n, dict)]}


@router.post("/rdap")
def rdap_lookup(body: RdapBody, ctx: Ctx = Depends(INVESTIGATORS), db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = check_write_inc(db, ctx, body.incident_id)
    domain = body.domain.strip().lower().replace("[.]", ".")
    if domain not in {i.normalized for i in inc.indicators if i.type == "domain"}:
        raise HTTPException(400, "Choose a domain extracted from this incident.")
    if domain.rsplit(".", 1)[-1] in ("example", "test", "invalid", "localhost"):
        raise HTTPException(400, "This is a reserved documentation domain (synthetic data) — it cannot exist in any registry.")
    try:
        info = parse_rdap(rdap_fetch(domain))
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except Exception as exc:
        raise HTTPException(503, f"RDAP lookup unavailable ({type(exc).__name__}). Check internet access; nothing was recorded.")
    lines = [f"RDAP registry lookup for {defang('http://' + domain).split('://')[1]} (performed by {ctx.user.display_name}, {A.utcnow():%d %b %Y %H:%M} UTC)",
             f"Registered: {info['registered'] or 'unknown'}", f"Expires: {info['expires'] or 'unknown'}", f"Registrar: {info['registrar'] or 'unknown'}",
             f"Status: {', '.join(info['status']) or 'unknown'}", f"Name servers: {', '.join(n for n in info['nameservers'] if n) or 'unknown'}",
             "Registrant contact details are not stored."]
    text = "\n".join(lines)
    ev = M.Evidence(id=M.next_id(db, "EV"), incident_id=inc.id, kind="text", filename=f"rdap-{domain}.txt", mime="text/plain", size=len(text), sha256=sha256_bytes(text.encode()),
                    stored_sha256="", extracted_text=text, meta={"origin": "RDAP", "domain": domain, **info}, submitted_by=ctx.handle, created_at=A.utcnow())
    db.add(ev)
    db.flush()
    db.add(M.CustodyEvent(evidence_id=ev.id, incident_id=inc.id, user=ctx.handle, action="ingest", sha256_expected=ev.sha256, sha256_actual=ev.sha256, integrity="baseline", at=A.utcnow()))
    pipeline.event(db, "evidence_added", f"RDAP registration data added for {domain}", actor="SENTINEL", investigation_id=inc.investigation_id, incident_id=inc.id,
                   description=f"Registered {info['registered'] or 'unknown'} via {info['registrar'] or 'unknown registrar'}.", why="Registration age helps separate throw-away domains from established ones.",
                   refs=[{"type": "evidence", "id": ev.id, "label": ev.id}])
    db.refresh(inc)
    preserved = [{"type": i.type, "value": i.value, "normalized": i.normalized, "details": i.details} for i in inc.indicators if i.type in ("phone_hash", "email_hash")]
    pipeline.analyze_incident(db, inc, preserved)
    A.audit(db, "rdap_lookup", domain, {"incident": inc.id})
    db.commit()
    return {"evidence_id": ev.id, **info}


class UrlRepBody(BaseModel):
    incident_id: str
    url: str = Field(..., max_length=2000)


@router.post("/url-reputation")
def url_reputation_lookup(body: UrlRepBody, ctx: Ctx = Depends(INVESTIGATORS), db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = check_write_inc(db, ctx, body.incident_id)
    if not url_intel.status()["available"]:
        raise HTTPException(503, "No URL reputation provider configured (set OMNIS_SAFE_BROWSING_API_KEY or OMNIS_VIRUSTOTAL_API_KEY).")
    raw_url = body.url.strip().replace("hxxps://", "https://").replace("hxxp://", "http://").replace("[.]", ".")
    if not (raw_url.startswith("http://") or raw_url.startswith("https://")):
        raw_url = "https://" + raw_url
    try:
        res = url_intel.check_url(raw_url)
    except Exception as exc:
        raise HTTPException(503, f"URL reputation lookup unavailable ({type(exc).__name__}).")
    A.audit(db, "url_reputation_lookup", inc.id, {"provider": res["provider"], "verdict": res["verdict"]})
    db.commit()
    return res


# ------------------------------------------------------------------ STIX 2.1 export
@router.get("/investigations/{inv_id}/stix")
def stix_export(inv_id: str, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> Response:
    inv = check_read_inv(db, ctx, inv_id)
    now = A.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000Z")
    ident = {"type": "identity", "spec_version": "2.1", "id": _sid("identity", "omnis-x"), "created": now, "modified": now, "name": "OMNIS X", "identity_class": "system"}
    objs: list[dict[str, Any]] = [ident]
    ids = {i.id for i in inv.incidents}
    pattern = {"domain": "domain-name:value", "url": "url:value", "email": "email-addr:value", "ip": "ipv4-addr:value"}
    seen = {}
    for i in inv.incidents:
        inc_id = _sid("incident", i.id)
        objs.append({"type": "incident", "spec_version": "2.1", "id": inc_id, "created": now, "modified": now, "created_by_ref": ident["id"], "name": f"{i.id}: {i.title}",
                     "description": i.summary, "labels": [i.detected_category, f"severity:{i.severity}", f"confidence:{i.confidence_level}"],
                     "confidence": int(round(i.confidence_score * 100))})
        for ind in i.indicators:
            if ind.type not in pattern:
                continue  # hashed personal identifiers are never exported
            value = ("http://" + ind.normalized) if ind.type == "url" else ind.normalized
            key = f"{ind.type}:{ind.normalized}"
            if key not in seen:
                sid = _sid("indicator", key)
                seen[key] = sid
                objs.append({"type": "indicator", "spec_version": "2.1", "id": sid, "created": now, "modified": now, "created_by_ref": ident["id"],
                             "name": f"{ind.type}: {ind.value}", "pattern": f"[{pattern[ind.type]} = '{value}']", "pattern_type": "stix", "valid_from": now,
                             "indicator_types": ["malicious-activity"] if not (ind.details or {}).get("official_match") else ["benign"]})
            objs.append({"type": "relationship", "spec_version": "2.1", "id": _sid("relationship", f"{key}>{i.id}"), "created": now, "modified": now,
                         "relationship_type": "related-to", "source_ref": seen[key], "target_ref": inc_id, "description": "Indicator extracted from the incident's evidence (observed)."})
    for r in db.scalars(select(M.Relationship)):
        if r.source_id in ids and r.target_id in ids and r.verification_status != "rejected":
            objs.append({"type": "relationship", "spec_version": "2.1", "id": _sid("relationship", r.id), "created": now, "modified": now, "relationship_type": "related-to",
                         "source_ref": _sid("incident", r.source_id), "target_ref": _sid("incident", r.target_id), "confidence": int(round(r.confidence_score * 100)),
                         "description": f"{r.nature} link ({r.verification_status}): {r.explanation}"})
    objs.append({"type": "grouping", "spec_version": "2.1", "id": _sid("grouping", inv.id), "created": now, "modified": now, "created_by_ref": ident["id"],
                 "name": f"{inv.id}: {inv.title}", "context": "suspicious-activity", "description": inv.conclusion, "object_refs": [o["id"] for o in objs if o["type"] != "identity"]})
    bundle = {"type": "bundle", "id": f"bundle--{uuid.uuid4()}", "objects": objs}
    A.audit(db, "stix_exported", inv.id, {"objects": len(objs)})
    db.commit()
    return Response(json.dumps(bundle, indent=1), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{inv.id}-stix21.json"'})


# ------------------------------------------------------------------ abuse-report draft (never sent)
@router.get("/incidents/{inc_id}/abuse-draft")
def abuse_draft(inc_id: str, domain: str, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = check_read_inc(db, ctx, inc_id)
    domain = domain.strip().lower().replace("[.]", ".")
    doms = {i.normalized: i for i in inc.indicators if i.type == "domain"}
    if domain not in doms:
        raise HTTPException(400, "Choose a domain extracted from this incident.")
    rdap = next((e.meta for e in inc.evidence if (e.meta or {}).get("origin") == "RDAP" and e.meta.get("domain") == domain), None)
    to = (rdap or {}).get("registrar_abuse_email") or "[registrar abuse contact — run an RDAP lookup to find it]"
    urls = [i.value for i in inc.indicators if i.type == "url" and domain in i.normalized]
    brand = ", ".join(inc.dna.fingerprint["brand_references"]) if inc.dna else ""
    org = db.get(M.Organisation, ctx.user.org_id) if ctx.user.org_id else None
    body = "\n".join([
        "Hello,", "",
        f"We are reporting abuse involving the domain {defang('http://' + domain).split('://')[1]}" + (f", which appears to impersonate {brand}." if brand else "."), "",
        f"Assessment: possible {(inc.detected_category or 'abuse').replace('_', ' ')} (severity {inc.severity}; evidence confidence {inc.confidence_level.replace('_', ' ')}).",
        f"First observed: {inc.observed_at:%d %b %Y %H:%M} UTC" if inc.observed_at else "First observed: unknown", "",
        "URLs (defanged — do not click):", *([f"  - {u}" for u in urls] or ["  - (domain only)"]), "",
        "Evidence (SHA-256 fingerprints held by us):", *[f"  - {e.id}: {e.sha256}" for e in inc.evidence][:6], "",
        "Please review the domain under your abuse policy and suspend it if it violates your terms. We can provide further evidence on request.", "",
        f"Regards,\n{ctx.user.display_name}\n{org.name if org else ''}\nReference: {inc.id}",
    ])
    A.audit(db, "abuse_draft_generated", inc.id, {"domain": domain})
    db.commit()
    return {"to": to, "subject": f"Abuse report: {defang('http://' + domain).split('://')[1]}{' impersonating ' + brand if brand else ''} [{inc.id}]", "body": body,
            "note": "Draft only. OMNIS X never sends it — review, then send it yourself from your official mailbox." + (" This sample uses a reserved .example domain that has no real registrar." if domain.endswith(".example") else "")}
