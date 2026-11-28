"""ORACLE — investigation orchestration.

One controlled pipeline (not a swarm of independent AI calls):
  SPECTRA (ingestion/OCR) → LINGUA (text) → SENTINEL (indicators) → DNA → NEXUS (comparison & relationships)
  → VERITAS (challenge, contradictions, gaps, confidence) → ORACLE summary
Every stage writes an event to the investigation log, which powers Timeline, Time Machine and Replay.
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Any, Iterable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as M
from ..auth import current_actor
from ..clock import now
from ..engine import coincidence, contradictions as contra, dna as dnamod, gaps as gapmod, indicators as indmod, lingua, llm, nexus, veritas
from ..engine.common import SEVERITY_LEVELS, confidence_level, ref
from ..engine.similarity import TextIndex

_synthetic: contextvars.ContextVar[bool] = contextvars.ContextVar("omnis_synthetic", default=False)

SOURCE_LABEL = {"sms": "SMS", "email": "Email", "url": "URL", "screenshot": "Screenshot", "image": "Image", "qr": "QR code",
                "pdf": "PDF document", "manual": "Analyst", "community": "Community", "social": "Social media", "phone_call": "Phone call"}
MACHINE_STATUS = {"supported": "supported", "unresolved": "unresolved", "weak_possible": "weak", "insufficient_information": "insufficient"}
HUMAN_REL_STATUS = {"verified", "rejected", "accepted_for_investigation", "marked_unresolved", "verification_requested"}


@contextmanager
def synthetic_mode():
    t = _synthetic.set(True)
    try:
        yield
    finally:
        _synthetic.reset(t)


def is_synthetic() -> bool:
    return _synthetic.get()


# ------------------------------------------------------------------ helpers
def event(db: Session, etype: str, title: str, *, actor: str = "ORACLE", investigation_id: str | None = None, incident_id: str | None = None,
          description: str = "", input: dict | None = None, result: dict | None = None, why: str = "", refs: list | None = None) -> M.TimelineEvent:
    who = current_actor.get()
    ev = M.TimelineEvent(investigation_id=investigation_id, incident_id=incident_id, event_type=etype, actor=actor, title=title,
                         description=description, input=input or {}, result=result or {}, why_it_matters=why, refs=refs or [],
                         is_synthetic=is_synthetic(), user_handle="" if who in ("system", "anonymous") else who, at=now())
    db.add(ev)
    return ev


def notify(db: Session, title: str, body: str, level: str = "info", link: str = "", investigation_id: str | None = None, user_id: str | None = None) -> None:
    """user_id → personal notification; otherwise visible to officials with access to investigation_id."""
    db.add(M.Notification(title=title, body=body, level=level, link=link, investigation_id=investigation_id, user_id=user_id, created_at=now()))


def references_payload(db: Session) -> list[dict[str, Any]]:
    return [{"id": r.id, "name": r.name, "aliases": r.aliases or [], "official_domains": r.official_domains or [],
             "official_emails": r.official_emails or [], "official_phones": r.official_phones or [], "brand_colors": r.brand_colors or [],
             "communication_policies": r.communication_policies or [], "visual_notes": r.visual_notes, "reference_image_hash": r.reference_image_hash}
            for r in db.scalars(select(M.ReferenceIdentity))]


def ctx_of(inc: M.Incident) -> dict[str, Any]:
    return {
        "id": inc.id, "fingerprint": inc.dna.fingerprint if inc.dna else None,
        "indicators": [{"id": i.id, "type": i.type, "normalized": i.normalized, "value": i.value, "evidence_id": i.evidence_id, "details": i.details or {}} for i in inc.indicators],
        "observed_at": inc.observed_at, "submitted_at": inc.submitted_at, "legit": (inc.analysis or {}).get("category") == "likely_legitimate_notice",
        "unknowns": inc.dna.unknowns if inc.dna else [], "text": inc.content_text or "", "evidence_ids": [e.id for e in inc.evidence],
        "image_evidence_ids": [e.id for e in inc.evidence if e.kind in ("image", "screenshot", "qr")], "source_type": inc.source_type,
        "investigation_id": inc.investigation_id, "claimed_org": inc.claimed_org, "category": inc.category, "description": inc.description,
    }


def _attach_evidence(ind: dict[str, Any], evidence: list[M.Evidence]) -> str | None:
    probes = [ind["normalized"].lower(), str(ind["value"]).lower().replace("[.]", ".")]
    if ind["type"] in ("phone_hash", "email_hash"):
        probes = [str(ind["value"]).lower()]
    for e in evidence:
        hay = (e.extracted_text or "").lower().replace("[.]", ".")
        if any(p and p in hay for p in probes):
            return e.id
    return evidence[0].id if evidence else None


# ------------------------------------------------------------------ incident analysis
def analyze_incident(db: Session, inc: M.Incident, preserved: list[dict[str, Any]], stage_log: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    stage_log = stage_log if stage_log is not None else []
    refs_payload = references_payload(db)
    brand_tokens = [n for r in refs_payload for n in [r["name"], *r["aliases"]]] + ([inc.claimed_org] if inc.claimed_org else [])
    inv = inc.investigation_id
    text = inc.content_text or ""

    # SENTINEL — indicators
    found, urls = indmod.extract(text, preserved, refs_payload, brand_tokens)
    for i in list(inc.indicators):
        db.delete(i)
    db.flush()
    for f in found:
        db.add(M.Indicator(incident_id=inc.id, evidence_id=_attach_evidence(f, inc.evidence), type=f["type"], value=f["value"][:500],
                           normalized=f["normalized"][:500], details=f["details"], created_at=now()))
    db.flush()
    db.refresh(inc)
    by_norm = {i.normalized: i.id for i in inc.indicators}
    for u in urls:
        u["indicator_id"] = by_norm.get((u["host"] + u["path"].rstrip("/")).lower())
    counts: dict[str, int] = {}
    for f in found:
        counts[f["type"]] = counts.get(f["type"], 0) + 1
    detail = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()) or "no indicators found"
    stage_log.append({"key": "indicators", "label": "Indicator extraction", "actor": "SENTINEL", "status": "done", "detail": detail})
    for w in db.scalars(select(M.IndicatorWatch)):
        if any(f["type"] == w.indicator_type and f["normalized"] == w.normalized for f in found) and w.investigation_id != inc.investigation_id:
            notify(db, "Watched indicator seen in a new report", f"{w.label} appeared in {inc.id} ({inc.investigation_id or 'triage queue'}).", "warning",
                   f"/incidents/{inc.id}", user_id=w.user_id)
            if w.investigation_id:
                notify(db, "Case alert: watched indicator reappeared", f"{w.label} appeared in {inc.id}.", "warning", f"/incidents/{inc.id}", investigation_id=w.investigation_id)
            event(db, "status_changed", f"Case alert: watched indicator in {inc.id}", actor="NEXUS", investigation_id=w.investigation_id, description=w.label,
                  why="Watches turn a known indicator into an early warning when it resurfaces.")
    event(db, "indicators_extracted", f"{len(found)} indicator(s) extracted from {inc.id}", actor="SENTINEL", investigation_id=inv, incident_id=inc.id,
          description=detail + ". URLs analysed offline; none were visited.", result={"counts": counts, "indicators": [f["value"] for f in found][:12]},
          why="Indicators are the only evidence that can directly link incidents.", refs=[ref("incident", inc.id)])

    # LINGUA
    L = lingua.analyze(text, inc.claimed_org, refs_payload)
    metas = []
    for e in inc.evidence:
        md = dict(e.meta or {})
        md.update({"kind": e.kind, "evidence_id": e.id, "perceptual_hash": e.perceptual_hash})
        metas.append(md)
    official = any(u["official_match"] for u in urls)
    category, why = dnamod.detect_category(L, urls, official)

    # DNA
    payload = dnamod.build({"observed_at": inc.observed_at, "submitted_at": inc.submitted_at, "source_type": inc.source_type, "category": inc.category},
                           L, urls, metas, found, category)
    payload["fingerprint"]["incident_id"] = inc.id
    if inc.dna is None:
        inc.dna = M.IncidentDNA(incident_id=inc.id, schema_version=payload["schema_version"], fingerprint=payload["fingerprint"],
                                attribute_confidence=payload["attribute_confidence"], unknowns=payload["unknowns"], semantic_terms=payload["semantic_terms"], created_at=now())
    else:
        inc.dna.fingerprint = payload["fingerprint"]
        inc.dna.attribute_confidence = payload["attribute_confidence"]
        inc.dna.unknowns = payload["unknowns"]
        inc.dna.semantic_terms = payload["semantic_terms"]
    fp = payload["fingerprint"]
    dna_detail = f"{fp['language']['primary']}, {fp['communication']['type'].replace('_', ' ')}, urgency {fp['urgency']['level']}, identity {fp['claimed_identity']['type'].replace('_', ' ')}; {len(payload['unknowns'])} unknown attribute(s)"
    stage_log.append({"key": "dna", "label": "Incident DNA generation", "actor": "LINGUA", "status": "done", "detail": dna_detail})
    event(db, "dna_created", f"Incident DNA generated for {inc.id}", actor="LINGUA", investigation_id=inv, incident_id=inc.id, description=dna_detail,
          result={"language": fp["language"]["primary"], "communication_type": fp["communication"]["type"], "urgency": fp["urgency"]["level"],
                  "unknowns": [u["attribute"] for u in payload["unknowns"]]},
          why="The fingerprint makes incidents comparable even when their wording or language differs.", refs=[ref("dna", inc.id)])

    # VERITAS — classification hypothesis
    cls = veritas.classify_incident(ctx_of(inc), L, urls, metas, category, why, refs_payload)
    analysis = {"lingua": {k: v for k, v in L.items() if k != "normalized"}, "urls": urls, "metas": metas, "category": category, "category_why": why}
    ai = None
    if llm.status()["configured"]:
        ai = llm.interpret({"category": category, "supporting": [s["text"] for s in cls["stages"]["supporting"]],
                            "contradicting": [s["text"] for s in cls["stages"]["contradicting"]]}, text)
    analysis["ai_interpretations"] = ai
    analysis["ai_status"] = llm.status()
    inc.analysis = analysis
    inc.detected_category = category
    inc.analysis_mode = "llm-assisted" if ai else "deterministic"
    upsert_hypothesis(db, cls, inv, reason=f"Analysis of {inc.id}")
    db.flush()

    stage_log.append({"key": "comparison", "label": "Pattern comparison", "actor": "NEXUS", "status": "running", "detail": ""})
    summary = reevaluate(db, focus_id=inc.id, reason=f"New incident {inc.id} analysed")
    stage_log[-1].update(status="done", detail=f"Compared with {summary['compared']} other incident(s)")
    stage_log.append({"key": "relationships", "label": "Relationship discovery", "actor": "NEXUS", "status": "done",
                      "detail": f"{summary['new_relationships']} new possible relationship(s); {summary['suppressed']} candidate(s) rejected as generic or weak"})
    stage_log.append({"key": "contradictions", "label": "Contradiction analysis", "actor": "VERITAS", "status": "done", "detail": f"{summary['new_contradictions']} new contradiction(s) recorded"})
    db.refresh(inc)
    stage_log.append({"key": "confidence", "label": "Confidence assessment", "actor": "VERITAS", "status": "done",
                      "detail": f"Severity {inc.severity}; confidence {inc.confidence_level.replace('_', ' ')}; completeness {inc.completeness_level.replace('_', ' ')} (three separate measures)"})
    stage_log.append({"key": "summary", "label": "Final investigation summary", "actor": "ORACLE", "status": "done", "detail": inc.summary[:180]})
    event(db, "analysis_completed", f"Analysis completed for {inc.id}", actor="ORACLE", investigation_id=inv, incident_id=inc.id, description=inc.summary,
          result={"severity": inc.severity, "confidence": inc.confidence_level, "completeness": inc.completeness_level},
          why="Severity, confidence and completeness are reported separately so none masks the others.", refs=[ref("incident", inc.id)])
    return stage_log


# ------------------------------------------------------------------ hypothesis persistence
def upsert_hypothesis(db: Session, p: dict[str, Any], investigation_id: str | None, reason: str) -> M.Hypothesis:
    h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.subject_key == p["subject_key"]))
    t = now()
    contra_n = len(p["stages"].get("contradicting", []))
    alt_n = len(p["stages"].get("alternatives", []))
    if h is None:
        h = M.Hypothesis(id=M.next_id(db, "HYP"), investigation_id=investigation_id, kind=p["kind"], subject_key=p["subject_key"],
                         incident_ids=p["incident_ids"], statement=p["statement"], is_synthetic=is_synthetic(), created_at=t)
        h.history = [
            {"at": t.isoformat(), "stage": "initial", "confidence": p["initial"], "level": confidence_level(p["initial"]),
             "conclusion": p["initial_conclusion"], "reason": "Initial assessment from supporting evidence only (before self-challenge)."},
            {"at": t.isoformat(), "stage": "challenged", "confidence": p["score"], "level": p["level"], "conclusion": p["conclusion"],
             "reason": f"Self-challenge applied: {contra_n} contradicting observation(s) and {alt_n} alternative explanation(s) considered."},
        ]
        db.add(h)
        db.flush()
        kind_label = {"classification": "Classification", "relationship": "Relationship", "campaign": "Campaign"}[p["kind"]]
        event(db, "hypothesis_challenged", f"{kind_label} hypothesis {h.id} challenged", actor="VERITAS", investigation_id=investigation_id,
              incident_id=p["incident_ids"][0] if p["incident_ids"] else None,
              description=f"{p['statement']} Confidence {confidence_level(p['initial']).replace('_', ' ')} → {p['level'].replace('_', ' ')} after challenge.",
              input={"supporting": len(p["stages"].get("supporting", []))}, result={"initial": p["initial"], "challenged": p["score"], "contradicting": contra_n, "alternatives": alt_n},
              why="VERITAS deliberately searches for evidence against its own hypothesis before stating a conclusion.", refs=[ref("hypothesis", h.id)])
    else:
        changed = abs((h.confidence_score or 0) - p["score"]) >= 0.01 or h.conclusion != p["conclusion"]
        if changed and h.review_status != "rejected":
            old_c = len((h.stages or {}).get("contradicting", []))
            old_s = len((h.stages or {}).get("supporting", []))
            new_s = len(p["stages"].get("supporting", []))
            detail = []
            if new_s != old_s:
                detail.append(f"supporting {old_s}→{new_s}")
            if contra_n != old_c:
                detail.append(f"contradicting {old_c}→{contra_n}")
            h.history = [*h.history, {"at": t.isoformat(), "stage": "re-evaluated", "confidence": p["score"], "level": p["level"], "conclusion": p["conclusion"],
                                      "reason": reason + (f" ({', '.join(detail)})" if detail else "")}]
            event(db, "hypothesis_revised", f"Hypothesis {h.id} revised", actor="VERITAS", investigation_id=h.investigation_id or investigation_id,
                  description=f"Confidence {h.confidence_level.replace('_', ' ')} → {p['level'].replace('_', ' ')}. {reason}.",
                  result={"from": h.confidence_score, "to": p["score"]}, why="Conclusions are revised as evidence changes rather than defended.", refs=[ref("hypothesis", h.id)])
        h.incident_ids = p["incident_ids"]
        h.statement = p["statement"]
        if h.status == "superseded":
            h.status = "open"
    h.stages = p["stages"]
    h.confidence_score = p["score"]
    h.confidence_level = p["level"]
    h.conclusion = p["conclusion"]
    h.updated_at = t
    return h


# ------------------------------------------------------------------ global re-evaluation
def reevaluate(db: Session, focus_id: str | None = None, reason: str = "Re-evaluation") -> dict[str, Any]:
    incs = [i for i in db.scalars(select(M.Incident).order_by(M.Incident.id)) if i.dna is not None]
    ctxs = {i.id: ctx_of(i) for i in incs}
    by_id = {i.id: i for i in incs}
    out = {"compared": max(0, len(incs) - 1), "new_relationships": 0, "suppressed": 0, "new_contradictions": 0}
    if not incs:
        return out
    index = TextIndex({i: c["text"] for i, c in ctxs.items()})
    stats = nexus.corpus_stats(list(ctxs.values()))
    existing = {(r.source_id, r.target_id): r for r in db.scalars(select(M.Relationship))}
    ids = sorted(ctxs)
    pairs = [(a, b) for x, a in enumerate(ids) for b in ids[x + 1:]
             if focus_id is None or focus_id in (a, b) or (a, b) in existing]
    suppressed = dict(M.get_setting(db, "nexus_suppressed") or {})
    refs_payload = references_payload(db)
    # re-challenge classification hypotheses with the latest evidence, references and confirmations
    for inc in incs:
        a = inc.analysis or {}
        if not a.get("lingua"):
            continue
        gap = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"confirm:{inc.id}"))
        conf = {"outcome": gap.outcome, "note": gap.note, "gap_id": gap.id} if gap and gap.status == "provided" and gap.outcome else None
        cls = veritas.classify_incident(ctxs[inc.id], a["lingua"], a.get("urls", []), a.get("metas", []), a.get("category", "unclassified"),
                                        a.get("category_why", []), refs_payload, confirmation=conf)
        upsert_hypothesis(db, cls, inc.investigation_id, reason)
    text_sims: dict[tuple[str, str], float] = {}
    gap_candidates: list[dict[str, Any]] = []

    for a, b in pairs:
        ca, cb = ctxs[a], ctxs[b]
        pf = nexus.pair_features(ca, cb, index, stats)
        text_sims[(a, b)] = pf["text"]["cosine"]
        dec = nexus.decide(pf["features"])
        rel = existing.get((a, b))
        key = f"{a}|{b}"
        if not dec["create"] and rel is None:
            if pf["features"]:
                suppressed[key] = {"pair": [a, b], "reason": dec["reason"], "features": [f["label"] for f in pf["features"]], "at": now().isoformat()}
                out["suppressed"] += 1
            else:
                suppressed.pop(key, None)
            continue
        suppressed.pop(key, None)
        contras = coincidence.pair_contradictions(ca, cb, pf["features"])
        alts = coincidence.alternatives(ca, cb, pf["features"], pf["text"], pf["dna"])
        coin = coincidence.assess(ca, cb, pf, contras, alts)
        human_verified = rel is not None and rel.verification_status == "verified"
        sc = nexus.score(pf["features"], contras, alts, human_verified)
        machine = MACHINE_STATUS[coin["assessment"]]
        inv = ca["investigation_id"] or cb["investigation_id"]
        t = now()
        if rel is None:
            rel = M.Relationship(id=M.next_id(db, "REL"), source_id=a, target_id=b, rel_type=dec["rel_type"], nature=dec["nature"],
                                 is_synthetic=is_synthetic(), created_at=t)
            rel.history = [{"at": t.isoformat(), "status": "proposed", "confidence": sc["initial"], "level": sc["initial_level"], "reason": f"Proposed by NEXUS: {dec['primary']}."},
                           {"at": t.isoformat(), "status": machine, "confidence": sc["score"], "level": sc["level"], "reason": "Challenged by VERITAS / Coincidence Detector: " + " ".join(coin["reasoning"])}]
            db.add(rel)
            db.flush()
            out["new_relationships"] += 1
            existing[(a, b)] = rel
            event(db, "relationship_proposed", f"Possible relationship {rel.id}: {a} ↔ {b}", actor="NEXUS", investigation_id=inv, incident_id=focus_id or a,
                  description=nexus.explanation_for(a, b, pf["features"], dec["nature"]),
                  result={"type": dec["rel_type"], "nature": dec["nature"], "initial_confidence": sc["initial"]},
                  why="A proposed link is a hypothesis to test, not a finding.", refs=[ref("relationship", rel.id), ref("incident", a), ref("incident", b)])
            event(db, "relationship_challenged", f"{rel.id} challenged → {coin['assessment_label']}", actor="VERITAS", investigation_id=inv, incident_id=focus_id or a,
                  description=" ".join(coin["reasoning"]), result={"assessment": coin["assessment"], "confidence": sc["score"], "contradictions": len(contras), "alternatives": len(alts)},
                  why="Every proposed relationship is immediately tested for coincidence and contradiction.", refs=[ref("relationship", rel.id)])
            if M.get_setting(db, "notify_relationships"):
                for inv_n in {ca["investigation_id"], cb["investigation_id"]}:
                    notify(db, f"New possible relationship {rel.id}", f"{a} ↔ {b}: {coin['assessment_label']} ({sc['level'].replace('_', ' ')} confidence)", "info", f"/graph?rel={rel.id}", investigation_id=inv_n)
        else:
            if abs(rel.confidence_score - sc["score"]) >= 0.01 or (rel.verification_status not in HUMAN_REL_STATUS and rel.verification_status != machine):
                rel.history = [*rel.history, {"at": t.isoformat(), "status": rel.verification_status if rel.verification_status in HUMAN_REL_STATUS else machine,
                                              "confidence": sc["score"], "level": sc["level"], "reason": reason}]
            rel.rel_type = dec.get("rel_type", rel.rel_type) if dec["create"] else rel.rel_type
            rel.nature = dec.get("nature", rel.nature) if dec["create"] else rel.nature
        rel.features = pf["features"]
        rel.supporting = [{"text": f"{f['label']}. {f['explanation']}", "kind": f["kind"], "refs": f["refs"], "distinctiveness": f["distinctiveness"]} for f in pf["features"]]
        rel.contradicting = contras
        rel.confidence_score = sc["score"]
        rel.confidence_level = sc["level"]
        rel.explanation = nexus.explanation_for(a, b, pf["features"], rel.nature)
        rel.coincidence = coin
        if rel.verification_status not in HUMAN_REL_STATUS:
            rel.verification_status = machine
        rel.updated_at = t
        rgaps = veritas.relationship_gaps(ca, cb, pf["features"])
        hyp = veritas.challenge_relationship(a, b, pf, contras, alts, sc, coin, rgaps)
        h = upsert_hypothesis(db, hyp, inv, reason)
        h.relationship_id = rel.id
        for g in rgaps:
            gap_candidates.append({**g, "hypothesis_id": h.id, "hypothesis_score": h.confidence_score, "incident_ids": [a, b]})
    M.set_setting(db, "nexus_suppressed", suppressed)
    db.flush()

    # campaign clusters (rejected or very-low relationships excluded)
    rels = list(db.scalars(select(M.Relationship)))
    usable = [r for r in rels if r.verification_status != "rejected" and r.confidence_level != "very_low"]
    cl = nexus.clusters([(r.source_id, r.target_id, r.confidence_score) for r in usable], ids)
    live_keys = set()
    for ci, members in enumerate(cl["clusters"]):
        if len(members) < 3:
            continue
        edges = [{"id": r.id, "source_id": r.source_id, "target_id": r.target_id, "nature": r.nature, "explanation": r.explanation,
                  "confidence_score": r.confidence_score, "confidence_level": r.confidence_level, "verification_status": r.verification_status}
                 for r in usable if r.source_id in members and r.target_id in members]
        camp = veritas.challenge_campaign(members, edges, ctxs, cl["density"][ci])
        live_keys.add(camp["subject_key"])
        inv_counts: dict[str, int] = {}
        for m in members:
            if ctxs[m]["investigation_id"]:
                inv_counts[ctxs[m]["investigation_id"]] = inv_counts.get(ctxs[m]["investigation_id"], 0) + 1
        inv = max(inv_counts, key=inv_counts.get) if inv_counts else None
        h = upsert_hypothesis(db, camp, inv, reason)
        for g in camp["stages"]["missing"]:
            gap_candidates.append({**g, "hypothesis_id": h.id, "hypothesis_score": h.confidence_score, "incident_ids": members})
    for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "campaign")):
        if h.subject_key not in live_keys and h.status != "superseded":
            h.status = "superseded"
            h.history = [*h.history, {"at": now().isoformat(), "stage": "superseded", "confidence": h.confidence_score, "level": h.confidence_level,
                                      "conclusion": h.conclusion, "reason": "The cluster this hypothesis described no longer exists (links were rejected or weakened)."}]
            event(db, "hypothesis_revised", f"Campaign hypothesis {h.id} superseded", actor="VERITAS", investigation_id=h.investigation_id,
                  description="Its supporting cluster dissolved after re-evaluation.", why="Hypotheses are retired when their evidence no longer holds.", refs=[ref("hypothesis", h.id)])

    # contradictions
    found: list[dict[str, Any]] = []
    for inc in incs:
        c = ctxs[inc.id]
        found += contra.incident_contradictions({**c, "category": inc.category}, inc.analysis or {}, refs_payload)
    found += contra.cross_contradictions(list(ctxs.values()), text_sims)
    for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.status != "superseded")):
        found += [dict(x, hypothesis_id=h.id) for x in contra.hypothesis_contradictions({"stages": h.stages, "subject_key": h.subject_key, "incident_ids": h.incident_ids, "statement": h.statement}, h.id)]
    for c in found:
        row = db.scalar(select(M.Contradiction).where(M.Contradiction.subject_key == c["subject_key"]))
        inv = next((ctxs[i]["investigation_id"] for i in c["incident_ids"] if i in ctxs and ctxs[i]["investigation_id"]), None)
        if row is None:
            row = M.Contradiction(id=M.next_id(db, "CON"), subject_key=c["subject_key"], investigation_id=inv, is_synthetic=is_synthetic(), created_at=now(),
                                  ctype=c["ctype"], incident_ids=c["incident_ids"], claim_a=c["claim_a"], claim_b=c["claim_b"], evidence=c["evidence"], significance=c["significance"])
            db.add(row)
            out["new_contradictions"] += 1
            db.flush()
            event(db, "contradiction_discovered", f"Contradiction {row.id}: {c['ctype'].replace('_', ' ')}", actor="VERITAS", investigation_id=inv,
                  incident_id=c["incident_ids"][0] if c["incident_ids"] else None, description=f"“{c['claim_a']['text']}” vs “{c['claim_b']['text']}”",
                  why=c["significance"], refs=[ref("contradiction", row.id), *[ref("incident", i) for i in c["incident_ids"]]])
            if M.get_setting(db, "notify_contradictions"):
                notify(db, f"Contradiction {row.id} found", c["claim_b"]["text"][:140], "warning", f"/contradictions?id={row.id}", investigation_id=inv)
        row.ctype = c["ctype"]
        row.incident_ids = c["incident_ids"]
        row.claim_a, row.claim_b, row.evidence, row.significance = c["claim_a"], c["claim_b"], c["evidence"], c["significance"]
        row.hypothesis_id = c.get("hypothesis_id")
        row.updated_at = now()

    # evidence gaps (classification gaps)
    for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "classification")):
        for g in h.stages.get("missing", []):
            gap_candidates.append({**g, "hypothesis_id": h.id, "hypothesis_score": h.confidence_score, "incident_ids": h.incident_ids})
    ranked = gapmod.prioritise(gap_candidates)
    live = {g["subject_key"] for g in ranked}
    for row in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "open")):
        if row.subject_key not in live:
            row.status = "resolved"
            row.note = "No longer applicable: the evidence it asked for is now available, or the hypothesis it served changed."
            event(db, "evidence_gap_identified", f"Evidence gap {row.id} resolved by new evidence", actor="VERITAS", investigation_id=row.investigation_id,
                  description=row.title, why="Gaps close when the missing evidence arrives.", refs=[ref("gap", row.id)])
    for g in ranked:
        row = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == g["subject_key"]))
        inv = next((ctxs[i]["investigation_id"] for i in g["incident_ids"] if i in ctxs and ctxs[i]["investigation_id"]), None)
        if row is None:
            row = M.EvidenceGap(id=M.next_id(db, "GAP"), subject_key=g["subject_key"], investigation_id=inv, is_synthetic=is_synthetic(), created_at=now(),
                                title=g["title"], why_it_matters=g["why_it_matters"], next_safe_step=g["next_safe_step"])
            db.add(row)
            db.flush()
            if g["priority"] == "high":
                event(db, "evidence_gap_identified", f"High-priority evidence gap {row.id}", actor="VERITAS", investigation_id=inv,
                      incident_id=g["incident_ids"][0] if g["incident_ids"] else None, description=g["title"], why=g["why_it_matters"], refs=[ref("gap", row.id)])
        row.title, row.why_it_matters, row.next_safe_step = g["title"], g["why_it_matters"], g["next_safe_step"]
        row.resolves, row.priority, row.priority_score, row.priority_reason, row.incident_ids = g["resolves"], g["priority"], g["priority_score"], g["priority_reason"], g["incident_ids"]
    db.flush()

    # per-incident measures
    rel_count: dict[str, int] = {}
    for r in rels:
        if r.verification_status != "rejected" and r.confidence_level not in ("very_low",):
            rel_count[r.source_id] = rel_count.get(r.source_id, 0) + 1
            rel_count[r.target_id] = rel_count.get(r.target_id, 0) + 1
    for inc in incs:
        finalize_incident(db, inc, rel_count.get(inc.id, 0), len(incs), reason)
    for inv in {i.investigation_id for i in incs if i.investigation_id}:
        recompute_investigation(db, inv)
    db.flush()
    return out


def _completeness_checks(db: Session, inc: M.Incident) -> list[dict[str, Any]]:
    a = inc.analysis or {}
    urls = a.get("urls", [])
    metas = a.get("metas", [])
    brands = [b["name"] for b in a.get("lingua", {}).get("brands", [])]
    refs_names = {r.name.lower() for r in db.scalars(select(M.ReferenceIdentity))}
    imgs = [m for m in metas if m.get("kind") in ("image", "screenshot", "qr")]
    emails = [m for m in metas if m.get("kind") == "email"]
    hyp_ids = [h.id for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.subject_key == f"cls:{inc.id}"))]
    reviewed = bool(hyp_ids) and db.scalar(select(M.Review).where(M.Review.target_id.in_(hyp_ids))) is not None
    confirm = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"confirm:{inc.id}"))
    headers_gap = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"headers:{inc.id}"))
    n = db.query(M.Incident).count()
    return [
        {"key": "text", "label": "Message text analysed", "applicable": True, "status": "done" if inc.content_text else "missing"},
        {"key": "urls", "label": "URL structure analysed (offline)", "applicable": bool(urls), "status": "done"},
        {"key": "ocr", "label": "Image text extracted (OCR)", "applicable": bool(imgs), "status": "done" if any(m.get("ocr", {}).get("available") for m in imgs) else "unavailable"},
        {"key": "qr", "label": "QR codes decoded", "applicable": bool(imgs), "status": "done"},
        {"key": "headers", "label": "Email headers examined", "applicable": inc.source_type == "email",
         "status": "done" if any(m.get("headers_complete") for m in emails) or (headers_gap and headers_gap.status == "provided") else "partial" if any(m.get("from_address") for m in emails) else "missing"},
        {"key": "reference", "label": "Compared with official reference identity", "applicable": bool(brands), "status": "done" if any(b.lower() in refs_names for b in brands) else "missing"},
        {"key": "cross", "label": "Compared against other incidents", "applicable": n > 1, "status": "done"},
        {"key": "contradictions", "label": "Contradiction check", "applicable": True, "status": "done"},
        {"key": "reputation", "label": "External reputation data", "applicable": bool(urls), "status": "unavailable"},
        {"key": "confirmation", "label": "Independent confirmation from the claimed organisation", "applicable": bool(brands), "status": "done" if confirm and confirm.status == "provided" else "missing"},
        {"key": "review", "label": "Human review of the assessment", "applicable": True, "status": "done" if reviewed else "missing"},
    ]


RECOMMENDED = {
    "credential_phishing": ["Do not open the link or enter any credentials.", "If credentials were entered, change the password through the official site (typed manually) and enable multi-factor authentication.",
                            "Report the message to the claimed organisation's IT/security team through a channel you already know is official.",
                            "Share a defanged advisory with the potentially targeted group — never re-share live links.", "Preserve the original message (with headers) as evidence."],
    "delivery_fee_scam": ["Do not pay. Check any genuine delivery status in the courier's official app or site, typed manually.", "If card details were entered, contact the card issuer using the number on the card.", "Report the sender to your carrier's spam-reporting service."],
    "advance_fee_or_financial_fraud": ["Do not send bank details, documents or fees.", "Confirm any benefit (scholarship, refund, prize) directly with the issuing organisation.", "If details were shared, alert the bank through its official number."],
    "callback_scam": ["Do not call the number in the message. Use the organisation's published number instead.", "Never share OTPs or remote-access codes over the phone."],
    "impersonation": ["Treat the message as unverified until confirmed via an official channel.", "Notify the impersonated organisation so it can warn its audience."],
    "likely_legitimate_notice": ["Verify by visiting the official portal directly (type the address manually).", "No security action is needed once verified; keep it as a reference sample of genuine communication."],
}
DEFAULT_RECOMMENDED = ["Avoid interacting with links, numbers or attachments until the message is verified.", "Report it through official channels and keep the original as evidence."]


def finalize_incident(db: Session, inc: M.Incident, related: int, total: int, reason: str) -> None:
    a = dict(inc.analysis or {})
    L = a.get("lingua")
    if not L:
        return
    sev = veritas.assess_severity(L, a.get("urls", []), a.get("category", "unclassified"), related, len(inc.content_text or ""))
    comp = veritas.assess_completeness(_completeness_checks(db, inc))
    h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.subject_key == f"cls:{inc.id}"))
    score = h.confidence_score if h else 0.0
    lvl = confidence_level(score)
    changed = abs((inc.confidence_score or 0) - score) >= 0.01 or not inc.confidence_history
    if changed:
        inc.confidence_history = [*(inc.confidence_history or []), {"at": now().isoformat(), "score": round(score, 3), "level": lvl,
                                                                     "reason": "Initial analysis" if not inc.confidence_history else reason}]
        if len(inc.confidence_history) > 1:
            event(db, "confidence_changed", f"{inc.id} confidence → {lvl.replace('_', ' ')}", actor="VERITAS", investigation_id=inc.investigation_id, incident_id=inc.id,
                  description=reason, result={"from": inc.confidence_score, "to": score}, why="Confidence is recorded over time so its changes can be explained.", refs=[ref("incident", inc.id)])
    if inc.severity != sev["level"] and inc.severity != "unassessed" and inc.confidence_history and len(inc.confidence_history) > 0 and inc.status != "new":
        event(db, "status_changed", f"{inc.id} severity {inc.severity} → {sev['level']}", actor="VERITAS", investigation_id=inc.investigation_id, incident_id=inc.id,
              description="; ".join(sev["drivers"][:3]), why="Severity reflects potential seriousness and changes as related reports appear.", refs=[ref("incident", inc.id)])
    inc.severity = sev["level"]
    inc.confidence_score, inc.confidence_level = round(score, 3), lvl
    inc.completeness_score, inc.completeness_level = comp["score"], comp["level"]
    a["severity"] = sev
    a["completeness"] = comp
    a["recommended_actions"] = RECOMMENDED.get(a.get("category"), DEFAULT_RECOMMENDED)
    a["related_count"] = related
    inc.analysis = a
    cat_label = veritas.CATEGORY_LABELS.get(a.get("category"), "message")
    brand = (L.get("brands") or [{}])[0].get("name") if L.get("brands") else None
    inc.summary = (f"{SOURCE_LABEL.get(inc.source_type, inc.source_type)} report assessed as a possible {cat_label}" + (f" referencing {brand}" if brand else "") +
                   f". Severity {sev['level']}; evidence confidence {lvl.replace('_', ' ')}; completeness {comp['level'].replace('_', ' ')}. "
                   f"{len(inc.indicators)} indicator(s) extracted; {related} possible relationship(s) with other incidents.")
    if inc.status in ("new", "analyzing"):
        inc.status = "analyzed"
    inc.updated_at = now()


def recompute_investigation(db: Session, inv_id: str) -> None:
    inv = db.get(M.Investigation, inv_id)
    if inv is None or not inv.incidents:
        return
    incs = inv.incidents
    sev_rank = {s: i for i, s in enumerate(SEVERITY_LEVELS)}
    inv.severity = min((i.severity for i in incs), key=lambda s: sev_rank.get(s, 99))
    ids = {i.id for i in incs}
    camps = [h for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "campaign", M.Hypothesis.status != "superseded")) if set(h.incident_ids) & ids]
    if camps:
        best = max(camps, key=lambda h: h.confidence_score)
        inv.confidence_score, inv.confidence_level, inv.conclusion = best.confidence_score, best.confidence_level, best.conclusion
    else:
        best_cls = max(incs, key=lambda i: i.confidence_score)
        inv.confidence_score, inv.confidence_level = best_cls.confidence_score, best_cls.confidence_level
        inv.conclusion = f"{len(incs)} incident(s) under investigation. No campaign-level relationship is currently supported by the evidence."
    open_high = db.query(M.EvidenceGap).filter(M.EvidenceGap.investigation_id == inv_id, M.EvidenceGap.status == "open", M.EvidenceGap.priority == "high").count()
    mean_c = sum(i.completeness_score for i in incs) / len(incs)
    inv.completeness_score = round(max(0.0, mean_c - min(0.15, 0.02 * open_high)), 3)
    from ..engine.common import completeness_level
    inv.completeness_level = completeness_level(inv.completeness_score)
    if inv.status == "open":
        inv.status = "in_progress"
    inv.updated_at = now()


# ------------------------------------------------------------------ human review
def review(db: Session, target_type: str, target_id: str, decision: str, reasoning: str, reviewer: str | None = None) -> dict[str, Any]:
    t = now()
    reviewer = reviewer or current_actor.get()
    inv = None
    result: dict[str, Any] = {}
    if target_type in ("hypothesis", "relationship"):
        if target_type == "relationship":
            rel = db.get(M.Relationship, target_id)
            if rel is None:
                raise KeyError(target_id)
            h = db.scalar(select(M.Hypothesis).where(M.Hypothesis.relationship_id == rel.id))
        else:
            h = db.get(M.Hypothesis, target_id)
            if h is None:
                raise KeyError(target_id)
            rel = db.get(M.Relationship, h.relationship_id) if h.relationship_id else None
        mapping = {"accept": ("accepted", "accepted_for_investigation", "accepted_for_investigation"), "reject": ("rejected", "rejected", "rejected"),
                   "unresolved": ("unresolved", "unresolved", "marked_unresolved"), "verify": ("verified", "verified", "verified")}
        if decision not in mapping:
            raise ValueError("decision must be accept | reject | unresolved | verify")
        rs, hs, rel_s = mapping[decision]
        if decision == "verify":
            # Two-person rule: the first "verify" only requests verification; a different investigator must confirm it.
            ids = [x for x in (h.id if h else None, rel.id if rel else None) if x]
            pending = db.scalar(select(M.Review).where(M.Review.target_id.in_(ids), M.Review.decision == "verify_requested").order_by(M.Review.id.desc()))
            done = db.scalar(select(M.Review).where(M.Review.target_id.in_(ids), M.Review.decision == "verify").order_by(M.Review.id.desc()))
            if pending is None or (done is not None and done.id > pending.id):
                db.add(M.Review(target_type=target_type, target_id=target_id, decision="verify_requested", reasoning=reasoning, reviewer=reviewer, is_synthetic=is_synthetic(), created_at=t))
                for obj in (h, rel):
                    if obj is not None:
                        obj.history = [*obj.history, {"at": t.isoformat(), "stage": "human_review", "status": "verification_requested", "confidence": obj.confidence_score,
                                                      "level": obj.confidence_level, "conclusion": getattr(obj, "conclusion", ""), "reason": f"Verification requested by {reviewer}: {reasoning}. Awaiting a second investigator."}]
                if rel:
                    rel.verification_status = "verification_requested"
                event(db, "human_review", f"Verification of {(h.id if h else target_id)} requested by {reviewer}", actor="ANALYST", investigation_id=h.investigation_id if h else None,
                      description=reasoning, why="Two-person rule: a second investigator must independently confirm a verification.", refs=[ref("hypothesis", h.id)] if h else [])
                db.flush()
                return {"hypothesis": h.id if h else None, "relationship": rel.id if rel else None, "status": "verification_requested"}
            if pending.reviewer == reviewer:
                raise ValueError(f"Two-person rule: verification was requested by {reviewer}; a different investigator must confirm it.")
            reasoning = f"{reasoning} (requested by {pending.reviewer}, confirmed by {reviewer})".strip()
        db.add(M.Review(target_type=target_type, target_id=target_id, decision=decision, reasoning=reasoning, reviewer=reviewer, is_synthetic=is_synthetic(), created_at=t))
        if h:
            h.review_status, h.status = rs, hs
            h.history = [*h.history, {"at": t.isoformat(), "stage": "human_review", "confidence": h.confidence_score, "level": h.confidence_level,
                                      "conclusion": h.conclusion, "reason": f"Analyst decision: {decision}. {reasoning}".strip()}]
            inv = h.investigation_id
        if rel:
            rel.verification_status = rel_s
            rel.history = [*rel.history, {"at": t.isoformat(), "status": rel_s, "confidence": rel.confidence_score, "level": rel.confidence_level, "reason": f"Analyst: {reasoning}"}]
        label = {"accept": "accepted for further investigation", "reject": "rejected", "unresolved": "marked unresolved", "verify": "verified"}[decision]
        event(db, "relationship_rejected" if (decision == "reject" and rel) else "human_review",
              f"{(h.id if h else target_id)} {label} by analyst", actor="ANALYST", investigation_id=inv, description=reasoning or "No reasoning recorded.",
              result={"decision": decision}, why="Human judgement is recorded explicitly and never overwritten by the machine.",
              refs=[r for r in [ref("hypothesis", h.id) if h else None, ref("relationship", rel.id) if rel else None] if r])
        reevaluate(db, reason=f"Analyst {label} {(h.id if h else target_id)}")
        result = {"hypothesis": h.id if h else None, "relationship": rel.id if rel else None, "status": hs}
    elif target_type == "contradiction":
        db.add(M.Review(target_type=target_type, target_id=target_id, decision=decision, reasoning=reasoning, reviewer=reviewer, is_synthetic=is_synthetic(), created_at=t))
        c = db.get(M.Contradiction, target_id)
        if c is None:
            raise KeyError(target_id)
        if decision not in ("unresolved", "under_review", "resolved", "invalid"):
            raise ValueError("decision must be unresolved | under_review | resolved | invalid")
        c.status = decision
        if reasoning:
            c.resolution = reasoning
        event(db, "human_review", f"Contradiction {c.id} marked {decision.replace('_', ' ')}", actor="ANALYST", investigation_id=c.investigation_id,
              description=reasoning, why="Contradictions are resolved by people with context, not hidden by the system.", refs=[ref("contradiction", c.id)])
        result = {"contradiction": c.id, "status": decision}
    elif target_type == "gap":
        db.add(M.Review(target_type=target_type, target_id=target_id, decision=decision, reasoning=reasoning, reviewer=reviewer, is_synthetic=is_synthetic(), created_at=t))
        g = db.get(M.EvidenceGap, target_id)
        if g is None:
            raise KeyError(target_id)
        if decision not in ("open", "provided", "not_obtainable", "confirmed_sent", "confirmed_not_sent"):
            raise ValueError("decision must be open | provided | not_obtainable | confirmed_sent | confirmed_not_sent")
        g.outcome = decision if decision.startswith("confirmed") else ""
        g.status, g.note = ("provided" if decision.startswith("confirmed") else decision), reasoning
        event(db, "human_review", f"Evidence gap {g.id} marked {decision.replace('_', ' ')}", actor="ANALYST", investigation_id=g.investigation_id,
              description=reasoning, why="Closing an evidence gap changes investigation completeness.", refs=[ref("gap", g.id)])
        reevaluate(db, reason=f"Evidence gap {g.id} marked {decision}")
        result = {"gap": g.id, "status": decision}
    else:
        raise ValueError("unknown target type")
    db.flush()
    return result


def related_incident_ids(db: Session, inc_id: str) -> list[str]:
    rels = db.scalars(select(M.Relationship).where(or_(M.Relationship.source_id == inc_id, M.Relationship.target_id == inc_id)))
    return sorted({r.target_id if r.source_id == inc_id else r.source_id for r in rels})


def iter_ids(rows: Iterable[Any]) -> list[str]:
    return [r.id for r in rows]
