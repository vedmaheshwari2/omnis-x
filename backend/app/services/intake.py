"""Incident intake: stage → privacy review → commit → analyse.

Staging lets the submitter see OCR/extracted text and the detected personal information *before*
anything is stored. Originals of personal data are never persisted; only masked text and salted
hashes are kept.
"""
from __future__ import annotations

import base64
import json
import secrets
import shutil
import time
from datetime import datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from .. import config, models as M
from ..clock import now
from ..engine import privacy, spectra
from ..auth import current_actor
from ..engine.common import ref, sha256_bytes
from . import cloud_memory, pipeline

STAGING = config.DATA_DIR / "staging"
STAGING.mkdir(parents=True, exist_ok=True)
STAGING_TTL_S = 3600
SOURCE_TYPES = {"sms", "email", "url", "screenshot", "image", "qr", "pdf", "manual", "community", "social", "phone_call"}


class IntakeError(ValueError):
    pass


def _cleanup_staging() -> None:
    cutoff = time.time() - STAGING_TTL_S
    for d in STAGING.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


def stage(files: list[tuple[str, bytes]], text: str = "", url: str = "", settings: dict[str, Any] | None = None, *, db: Session | None = None) -> dict[str, Any]:
    _cleanup_staging()
    settings = settings or {}
    if len(files) > config.MAX_FILES_PER_INCIDENT:
        raise IntakeError(f"At most {config.MAX_FILES_PER_INCIDENT} files per incident.")
    token = secrets.token_urlsafe(18)
    d = STAGING / token
    d.mkdir()
    items: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []

    def add_text_item(kind: str, body: str, origin: str) -> None:
        body = body[: config.MAX_TEXT_CHARS]
        if kind == "text" and spectra.looks_like_email(body):
            r = spectra.process_email(body)
            items.append({"sid": f"s{len(items) + 1}", "kind": "email", "filename": "pasted-email.txt", "mime": "message/rfc822", "size": len(body.encode()),
                          "sha256": sha256_bytes(body.encode()), "text": r["text"], "meta": {**r["meta"], "origin": origin}, "perceptual_hash": "", "file": None})
            steps.extend(r["steps"])
        else:
            items.append({"sid": f"s{len(items) + 1}", "kind": kind, "filename": "", "mime": "text/plain", "size": len(body.encode()),
                          "sha256": sha256_bytes(body.encode()), "text": body, "meta": {"origin": origin}, "perceptual_hash": "", "file": None})
            steps.append({"stage": "text_extraction", "status": "done", "detail": f"{len(body)} characters of {origin}"})

    if text.strip():
        add_text_item("text", text.strip(), "pasted text")
    if url.strip():
        add_text_item("url", url.strip(), "submitted URL (not visited)")
    for name, data in files:
        fname = spectra.safe_filename(name)
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise IntakeError(f"'{fname}' exceeds the {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
        if not data:
            raise IntakeError(f"'{fname}' is empty.")
        mime = spectra.sniff(data, fname)
        sid = f"s{len(items) + 1}"
        stored = d / f"{sid}.bin"
        if mime.startswith("image/"):
            r = spectra.process_image(data)
            stored.write_bytes(r["sanitized"])
            kind = "qr" if r["meta"].get("qr_payloads") else "image"
            items.append({"sid": sid, "kind": kind, "filename": fname, "mime": r["stored_mime"], "size": len(data), "sha256": sha256_bytes(data),
                          "text": r["text"], "meta": r["meta"], "perceptual_hash": r["perceptual_hash"], "file": stored.name})
            steps.extend({**s, "file": fname} for s in r["steps"])
        elif mime == "application/pdf":
            r = spectra.process_pdf(data)
            stored.write_bytes(data)
            items.append({"sid": sid, "kind": "pdf", "filename": fname, "mime": mime, "size": len(data), "sha256": sha256_bytes(data),
                          "text": r["text"], "meta": r["meta"], "perceptual_hash": "", "file": stored.name})
            steps.extend({**s, "file": fname} for s in r["steps"])
        else:
            body = data.decode("utf-8", errors="replace")
            if mime == "message/rfc822" or spectra.looks_like_email(body):
                r = spectra.process_email(body)
                stored.write_bytes(data)
                items.append({"sid": sid, "kind": "email", "filename": fname, "mime": "message/rfc822", "size": len(data), "sha256": sha256_bytes(data),
                              "text": r["text"], "meta": r["meta"], "perceptual_hash": "", "file": stored.name})
                steps.extend({**s, "file": fname} for s in r["steps"])
            else:
                items.append({"sid": sid, "kind": "text", "filename": fname, "mime": "text/plain", "size": len(data), "sha256": sha256_bytes(data),
                              "text": body[: config.MAX_TEXT_CHARS], "meta": {"origin": "uploaded text file"}, "perceptual_hash": "", "file": None})
                steps.append({"stage": "text_extraction", "status": "done", "detail": f"{len(body)} characters", "file": fname})
    detections = []
    for it in items:
        for det in privacy.detect(it["text"], settings):
            det["id"] = f"{it['sid']}:{det['id']}"
            det["item"] = it["sid"]
            detections.append(det)
    manifest = {"created": time.time(), "items": items, "steps": steps, "detections": detections}
    (d / "manifest.json").write_text(json.dumps(manifest))
    staged_files = {it["file"]: (d / it["file"]).read_bytes() for it in items if it.get("file") and (d / it["file"]).exists()}
    if db is not None:
        cutoff = time.time() - STAGING_TTL_S
        db.execute(delete(M.StagedSubmission).where(M.StagedSubmission.created_ts < cutoff))
        db.add(M.StagedSubmission(
            token=token,
            manifest=manifest,
            files_b64={fname: base64.b64encode(raw).decode("ascii") for fname, raw in staged_files.items()},
            created_ts=manifest["created"],
        ))
        db.commit()
    cloud_memory.save_staged(token, manifest, staged_files)
    return {
        "token": token,
        "items": [{k: v for k, v in it.items() if k not in ("file",)} for it in items],
        "steps": steps,
        "privacy": {"detections": [{k: v for k, v in x.items() if k not in ("start", "end")} for x in detections], "count": len(detections)},
        "ai_status": pipeline.llm.status(),
    }


def preview_masked(token: str, decisions: dict[str, bool], *, db: Session | None = None) -> list[dict[str, Any]]:
    m = _load(token, db=db)
    out = []
    for it in m["items"]:
        dets = [x for x in m["detections"] if x["item"] == it["sid"]]
        out.append({"sid": it["sid"], "masked": privacy.apply(it["text"], dets, decisions)})
    return out


def _load(token: str, db: Session | None = None) -> dict[str, Any]:
    if not token or "/" in token or ".." in token:
        raise IntakeError("Invalid staging token.")
    dest_dir = STAGING / token
    p = dest_dir / "manifest.json"
    if not p.exists():
        if db is not None:
            row = db.get(M.StagedSubmission, token)
            if row is not None:
                dest_dir.mkdir(parents=True, exist_ok=True)
                (dest_dir / "manifest.json").write_text(json.dumps(row.manifest))
                for fname, b64 in (row.files_b64 or {}).items():
                    (dest_dir / fname).write_bytes(base64.b64decode(b64))
                return row.manifest
        restored = cloud_memory.load_staged(token, dest_dir)
        if restored is not None:
            return restored
        raise IntakeError("Staged submission not found or expired. Please re-submit the evidence.")
    return json.loads(p.read_text())


def commit(db: Session, token: str, details: dict[str, Any], decisions: dict[str, bool] | None = None, *, incident_id: str | None = None) -> dict[str, Any]:
    """Create (or extend, when incident_id is given) an incident from staged evidence and analyse it."""
    m = _load(token, db=db)
    decisions = decisions or {}
    items = m["items"]
    stage_log: list[dict[str, Any]] = []
    t = now()
    extending = incident_id is not None
    if extending:
        inc = db.get(M.Incident, incident_id)
        if inc is None:
            raise IntakeError("Incident not found.")
    else:
        settings = M.all_settings(db)
        # defence in depth: reporter-entered free text is privacy-masked too
        title = privacy.apply((details.get("title") or "").strip()[:200], privacy.detect((details.get("title") or "").strip()[:200], settings))
        description = (details.get("description") or "").strip()[:5000]
        description = privacy.apply(description, privacy.detect(description, settings))
        if not items and description:
            items = [{"sid": "s1", "kind": "text", "filename": "", "mime": "text/plain", "size": len(description.encode()), "sha256": sha256_bytes(description.encode()),
                      "text": description, "meta": {"origin": "incident description"}, "perceptual_hash": "", "file": None}]
            m["detections"] = [dict(x, id=f"s1:{x['id']}", item="s1") for x in privacy.detect(description, {})]
        if not items:
            raise IntakeError("Provide at least one piece of evidence or a description.")
        if not title:
            raise IntakeError("Incident title is required.")
        source = details.get("source_type") or "manual"
        if source not in SOURCE_TYPES:
            raise IntakeError(f"Unknown source type '{source}'.")
        observed = details.get("observed_at")
        observed_dt = None
        if observed:
            try:
                observed_dt = datetime.fromisoformat(str(observed).replace("Z", "")) if not isinstance(observed, datetime) else observed
            except ValueError:
                raise IntakeError("observed_at must be an ISO date/time.")
        inv_id = details.get("investigation_id")
        if inv_id and db.get(M.Investigation, inv_id) is None:
            raise IntakeError("Investigation not found.")
        actor = details.get("_user") or {}
        triage = actor.get("triage", False)
        consent = details.get("consent") if details.get("consent") in ("anonymous", "investigators_only", "contact_ok") else "anonymous"
        if triage:
            inv_id = None  # citizen / anonymous submissions enter the triage queue
        elif not inv_id:
            inv = M.Investigation(id=M.next_id(db, "INV"), title=details.get("investigation_title") or f"Investigation: {title}", is_synthetic=pipeline.is_synthetic(), created_at=t, updated_at=t,
                                  owner_id=actor.get("id"), team_id=actor.get("team_id"), org_id=actor.get("org_id"))
            db.add(inv)
            db.flush()
            inv_id = inv.id
            pipeline.event(db, "status_changed", f"Investigation {inv.id} opened", actor="ORACLE", investigation_id=inv.id, description=inv.title, why="Every incident belongs to an investigation with its own event log.", refs=[ref("investigation", inv.id)])
        inc = M.Incident(id=M.next_id(db, "INC"), investigation_id=inv_id, title=title, description=description, category=(details.get("category") or "unknown")[:48],
                         reporter_user_id=actor.get("reporter_user_id"), consent=consent, org_id=actor.get("org_id"),
                         claimed_org=(details.get("claimed_org") or "").strip()[:160], source_type=source, observed_at=observed_dt, submitted_at=t,
                         notes=(details.get("notes") or "")[:5000], status="analyzing", is_synthetic=pipeline.is_synthetic(), reporter_alias=(details.get("reporter_alias") or "")[:64],
                         created_at=t, updated_at=t)
        db.add(inc)
        db.flush()
        pipeline.event(db, "incident_submitted", f"{inc.id} submitted: {title}", actor="INTAKE", investigation_id=inv_id, incident_id=inc.id,
                       description=f"Source: {source}. {len(items)} evidence item(s).", input={"source_type": source, "claimed_org": inc.claimed_org, "category": inc.category},
                       why="The starting point of the evidence record.", refs=[ref("incident", inc.id)])
    stage_log.append({"key": "ingestion", "label": "Evidence ingestion", "actor": "SPECTRA", "status": "done",
                      "detail": f"{len(items)} item(s) validated by content signature; nothing executed or opened"})
    preserved: list[dict[str, Any]] = []
    privacy_items = []
    new_ev = []
    for it in items:
        dets = [x for x in m["detections"] if x["item"] == it["sid"]]
        masked = privacy.apply(it["text"], dets, decisions)
        applied = [x for x in dets if decisions.get(x["id"], x["mask"])]
        preserved += privacy.preserved_indicators(applied)
        privacy_items.append(privacy.summarize(dets, decisions))
        ev = M.Evidence(id=M.next_id(db, "EV"), incident_id=inc.id, kind=it["kind"], filename=it["filename"], mime=it["mime"], size=it["size"], sha256=it["sha256"],
                        extracted_text=masked, meta=it["meta"], perceptual_hash=it["perceptual_hash"], created_at=now(), submitted_by=current_actor.get())
        if it.get("file"):
            dest_dir = config.EVIDENCE_DIR / inc.id
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f"{ev.id}.bin"
            shutil.copyfile(STAGING / token / it["file"], dest)
            raw_ev = dest.read_bytes()
            ev.stored_path = str(dest.relative_to(config.EVIDENCE_DIR)).replace("\\", "/")
            ev.stored_sha256 = sha256_bytes(raw_ev)
            ev.content_bytes = raw_ev
            cloud_memory.save_evidence(ev.stored_path, raw_ev)
        db.add(ev)
        db.add(M.CustodyEvent(evidence_id=ev.id, incident_id=inc.id, user=current_actor.get(), action="ingest", sha256_expected=it["sha256"],
                              sha256_actual=ev.stored_sha256 or it["sha256"], integrity="baseline", at=now()))
        new_ev.append(ev)
        pipeline.event(db, "evidence_added" if extending else "evidence_ingested", f"Evidence {ev.id} ({it['kind']}) {'added to' if extending else 'ingested for'} {inc.id}", actor="SPECTRA",
                       investigation_id=inc.investigation_id, incident_id=inc.id, description=(it["filename"] or it["meta"].get("origin", "")) + f" — {len(masked)} characters after masking",
                       result={"kind": it["kind"], "sha256": it["sha256"][:16], "masked_items": len(applied)}, why="Evidence is fingerprinted (SHA-256) so its integrity can be checked later.",
                       refs=[ref("evidence", ev.id)])
        if it["meta"].get("ocr", {}).get("available"):
            pipeline.event(db, "ocr_performed", f"OCR read {len(it['text'])} characters from {ev.id}", actor="SPECTRA", investigation_id=inc.investigation_id, incident_id=inc.id,
                           description=f"Mean word confidence {it['meta']['ocr'].get('confidence', 0):.0%}.", why="Text inside images becomes searchable, comparable evidence.", refs=[ref("evidence", ev.id)])
    db.flush()
    ocr_steps = [s for s in m["steps"] if s["stage"] in ("ocr", "qr_decode")]
    stage_log.append({"key": "text", "label": "Text extraction", "actor": "LINGUA", "status": "done", "detail": f"{sum(len(e.extracted_text) for e in new_ev)} characters extracted and privacy-masked"})
    stage_log.append({"key": "ocr", "label": "OCR", "actor": "SPECTRA", "status": ("done" if any(s["status"] == "done" and s["stage"] == "ocr" for s in ocr_steps) else "skipped" if not ocr_steps else "unavailable"),
                      "detail": "; ".join(s["detail"] for s in ocr_steps) or "No images to read"})
    db.refresh(inc)
    inc.content_text = "\n\n".join(e.extracted_text for e in inc.evidence if e.extracted_text)
    prev = dict(inc.privacy or {})
    items_priv = [*(prev.get("items") or []), *[x for p in privacy_items for x in p["items"]]]
    inc.privacy = {"detected": len(items_priv), "masked": sum(1 for x in items_priv if x["mask"]), "items": items_priv,
                   "preserved_hashes": len(preserved) + prev.get("preserved_hashes", 0)}
    old_preserved = [{"type": i.type, "value": i.value, "normalized": i.normalized, "details": i.details} for i in inc.indicators if i.type in ("phone_hash", "email_hash")]
    pipeline.analyze_incident(db, inc, preserved + old_preserved, stage_log)
    if extending:
        pipeline.reevaluate(db, focus_id=inc.id, reason=f"New evidence {', '.join(e.id for e in new_ev)} added to {inc.id}")
    db.execute(delete(M.StagedSubmission).where(M.StagedSubmission.token == token))
    db.flush()
    shutil.rmtree(STAGING / token, ignore_errors=True)
    cloud_memory.delete_staged(token)
    return {"incident_id": inc.id, "investigation_id": inc.investigation_id, "stages": stage_log, "evidence_ids": [e.id for e in new_ev]}
