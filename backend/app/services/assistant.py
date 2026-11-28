"""Investigator assistant — grounded strictly in the investigation record.

Deterministic intent routing answers the supported question types directly from the database, with
clickable references. If an LLM is configured it may answer other questions, but only from a context
built from the same records, and answers citing unknown identifiers are discarded.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as M
from ..engine import coincidence, llm, nexus
from ..engine.similarity import TextIndex, dna_similarity
from . import pipeline

ID_RE = re.compile(r"\b(INC|REL|HYP|CON|GAP|EV|INV|RPT)-(\d{1,4})\b", re.I)


def _norm_id(p: str, n: str) -> str:
    return f"{p.upper()}-{int(n):04d}"


def _r(t: str, i: str, label: str | None = None) -> dict[str, str]:
    return {"type": t, "id": i, "label": label or i}


import contextvars

_ALLOWED_CV: contextvars.ContextVar = contextvars.ContextVar("omnis_assistant_allowed", default=None)


def answer(db: Session, question: str, investigation_id: str | None = None, incident_id: str | None = None, allowed: set[str] | None = None) -> dict[str, Any]:
    _ALLOWED_CV.set(allowed)
    q = (question or "").strip()
    if not q:
        return {"answer": "Ask a question about the current investigation.", "refs": [], "grounding": "none"}
    ql = q.lower()
    ids = [_norm_id(p, n) for p, n in ID_RE.findall(q)]
    incs = [i for i in ids if i.startswith("INC")]
    if incident_id and incident_id not in incs:
        incs = [incident_id, *incs] if ("this" in ql or len(incs) < 2) else incs
    inv = db.get(M.Investigation, investigation_id) if investigation_id else None
    if inv is None and incs:
        first = db.get(M.Incident, incs[0])
        inv = db.get(M.Investigation, first.investigation_id) if first and first.investigation_id else None

    if re.search(r"\b(why|how)\b.*\b(connect|connected|related|linked|link)\b", ql) and len(incs) >= 2:
        return _why_connected(db, incs[0], incs[1])
    if re.search(r"contradict|conflict|weaken", ql):
        return _contradictions(db, inv, incs, ids)
    if re.search(r"missing|gap|what.*(don't|do not) know|unknown", ql):
        return _missing(db, inv, incs)
    if re.search(r"similar", ql):
        target = incs[0] if incs else None
        return _similar(db, target, inv)
    if "confidence" in ql and re.search(r"chang|why|move|drop|rise|increase|decrease", ql):
        return _confidence_change(db, incs, ids, inv)
    if re.search(r"directly supported|direct evidence|observed|evidence[- ]backed|supported by evidence", ql):
        return _direct(db, inv, incs)
    if re.search(r"summar|overview|brief me|what do we know", ql):
        return _summary(db, inv, incs)
    if re.search(r"timeline|when|sequence|chronolog", ql):
        return _timeline(db, inv, incs)
    if re.search(r"status|review", ql):
        return _status(db, inv)
    if re.search(r"severity|serious|how bad", ql):
        return _severity(db, inv, incs)
    if llm.status()["configured"] and inv:
        ctx, allowed = _context(db, inv)
        res = llm.answer(q, ctx, allowed)
        if res:
            return {"answer": res["answer"], "refs": [_r(i.split("-")[0].lower(), i) for i in res["refs"]], "grounding": "llm (context-restricted)"}
    return {"answer": "I can only answer from the investigation record. Try: “Why is INC-0001 connected to INC-0002?”, “What evidence contradicts the current hypothesis?”, "
                      "“Which information is still missing?”, “Show me incidents with similar characteristics.”, “Why did confidence change?”, “Summarize this investigation.”, "
                      "or “Which conclusions are directly supported by evidence?”" + ("" if llm.status()["configured"] else " (Free-form AI answers are unavailable: no AI provider is configured.)"),
            "refs": [], "grounding": "none"}


def _why_connected(db: Session, a: str, b: str) -> dict[str, Any]:
    x, y = sorted([a, b])
    rel = db.scalar(select(M.Relationship).where(M.Relationship.source_id == x, M.Relationship.target_id == y))
    if rel is None:
        ia, ib = db.get(M.Incident, x), db.get(M.Incident, y)
        if not ia or not ib:
            return {"answer": f"I have no record of {x if not ia else y}.", "refs": [], "grounding": "deterministic"}
        sup = (M.get_setting(db, "nexus_suppressed") or {}).get(f"{x}|{y}")
        txt = f"No relationship between {x} and {y} is recorded. "
        txt += f"NEXUS considered the pair and did not propose one: {sup['reason']} (features seen: {', '.join(sup['features'])})." if sup else "Nothing distinctive was found that connects them."
        return {"answer": txt + " Absence of a recorded link does not prove they are unrelated.", "refs": [_r("incident", x), _r("incident", y), _r("coincidence", f"{x}|{y}", "Open in Coincidence Detector")], "grounding": "deterministic"}
    lines = [f"**{rel.id}** links {x} and {y} by {'directly observed shared evidence' if rel.nature == 'observed' else 'inferred similarity'} "
             f"({rel.confidence_level.replace('_', ' ')} confidence; status: {rel.verification_status.replace('_', ' ')}).", "", "Supporting:"]
    lines += [f"• {s['text']}" for s in rel.supporting[:5]]
    if rel.contradicting:
        lines += ["", "Against:"] + [f"• {c['text']}" for c in rel.contradicting[:4]]
    coin = rel.coincidence or {}
    if coin:
        lines += ["", f"Coincidence assessment: {coin.get('assessment_label')}. " + " ".join(coin.get("reasoning", []))]
    refs = [_r("relationship", rel.id), _r("incident", x), _r("incident", y)]
    for s in rel.supporting[:4]:
        refs += [r for r in s.get("refs", []) if r["type"] in ("evidence", "indicator")]
    return {"answer": "\n".join(lines), "refs": _dedupe(refs), "grounding": "deterministic"}


def _hyp_scope(db: Session, inv: M.Investigation | None, incs: list[str], ids: list[str]) -> list[M.Hypothesis]:
    hyps = [db.get(M.Hypothesis, i) for i in ids if i.startswith("HYP")]
    hyps = [h for h in hyps if h]
    if hyps:
        return hyps
    pool = [h for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.status != "superseded"))]
    if incs:
        return [h for h in pool if set(h.incident_ids) & set(incs)]
    if inv:
        ids_ = {i.id for i in inv.incidents}
        return [h for h in pool if set(h.incident_ids) & ids_]
    return pool


def _main_hyp(hyps: list[M.Hypothesis]) -> M.Hypothesis | None:
    camp = [h for h in hyps if h.kind == "campaign"]
    return max(camp or hyps, key=lambda h: h.confidence_score, default=None)


def _contradictions(db: Session, inv: M.Investigation | None, incs: list[str], ids: list[str]) -> dict[str, Any]:
    hyps = _hyp_scope(db, inv, incs, ids)
    h = _main_hyp(hyps)
    if not h:
        return {"answer": "There is no hypothesis in scope to challenge.", "refs": [], "grounding": "deterministic"}
    lines = [f"Current hypothesis **{h.id}**: {h.statement}", ""]
    contra = h.stages.get("contradicting", [])
    lines += (["Evidence against it:"] + [f"• {c['text']}" for c in contra]) if contra else ["No contradicting evidence is recorded for it — which is not the same as it being correct."]
    rows = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & set(h.incident_ids)]
    if rows:
        lines += ["", "Recorded contradictions involving its incidents:"] + [f"• {c.id} ({c.status.replace('_', ' ')}): “{c.claim_a['text']}” vs “{c.claim_b['text']}”" for c in rows[:6]]
    alts = h.stages.get("alternatives", [])
    if alts:
        lines += ["", "Alternative explanations still open: " + "; ".join(f"{a['explanation']} ({a['plausibility']})" for a in alts[:4])]
    return {"answer": "\n".join(lines), "refs": _dedupe([_r("hypothesis", h.id)] + [_r("contradiction", c.id) for c in rows[:6]]), "grounding": "deterministic"}


def _missing(db: Session, inv: M.Investigation | None, incs: list[str]) -> dict[str, Any]:
    q = select(M.EvidenceGap).where(M.EvidenceGap.status == "open").order_by(M.EvidenceGap.priority_score.desc())
    gaps = list(db.scalars(q))
    if incs:
        gaps = [g for g in gaps if set(g.incident_ids) & set(incs)]
    elif inv:
        gaps = [g for g in gaps if g.investigation_id == inv.id]
    if not gaps:
        return {"answer": "No open evidence gaps are recorded for this scope.", "refs": [], "grounding": "deterministic"}
    lines = ["Most useful missing evidence (ranked by how much uncertainty it could resolve):", ""]
    for g in gaps[:6]:
        lines.append(f"• **{g.id}** [{g.priority}] {g.title} — {g.why_it_matters} Next safe step: {g.next_safe_step}")
    if len(gaps) > 6:
        lines.append(f"…and {len(gaps) - 6} more in the Missing Evidence dashboard.")
    return {"answer": "\n".join(lines), "refs": [_r("gap", g.id) for g in gaps[:6]], "grounding": "deterministic"}


def _similar(db: Session, target: str | None, inv: M.Investigation | None) -> dict[str, Any]:
    if not target:
        if inv and inv.incidents:
            target = inv.incidents[0].id
        else:
            return {"answer": "Name an incident (e.g. INC-0001) to find similar ones.", "refs": [], "grounding": "deterministic"}
    t = db.get(M.Incident, target)
    if not t or not t.dna:
        return {"answer": f"I have no DNA for {target}.", "refs": [], "grounding": "deterministic"}
    others = [i for i in db.scalars(select(M.Incident)) if i.id != t.id and i.dna and (_ALLOWED_CV.get() is None or i.id in _ALLOWED_CV.get())]
    scored = sorted(((dna_similarity(t.dna.fingerprint, o.dna.fingerprint), o) for o in others), key=lambda x: -x[0]["overall"])[:5]
    lines = [f"Incidents whose DNA most resembles {t.id} (similarity is not evidence of common origin):", ""]
    for s, o in scored:
        same = [k.replace("_", " ") for k, d in s["dimensions"].items() if d["status"] == "same"]
        lines.append(f"• {o.id} — overall {s['overall']:.0%}, intent {s['intent']:.0%}; same: {', '.join(same[:5]) or 'nothing'}")
    return {"answer": "\n".join(lines), "refs": [_r("incident", o.id) for _, o in scored] + [_r("dna", ",".join([t.id] + [o.id for _, o in scored[:2]]), "Compare DNA")], "grounding": "deterministic"}


def _confidence_change(db: Session, incs: list[str], ids: list[str], inv: M.Investigation | None) -> dict[str, Any]:
    hyps = [db.get(M.Hypothesis, i) for i in ids if i.startswith("HYP")]
    hyps = [h for h in hyps if h]
    if not hyps and incs:
        hyps = [h for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.subject_key == f"cls:{incs[0]}"))]
    if not hyps and inv:
        hyps = [h for h in [_main_hyp(_hyp_scope(db, inv, [], []))] if h]
    if not hyps:
        return {"answer": "Name an incident or hypothesis to explain its confidence history.", "refs": [], "grounding": "deterministic"}
    h = hyps[0]
    lines = [f"Confidence history for **{h.id}** ({h.statement}):", ""]
    for x in h.history:
        lines.append(f"• {x['at'][:16].replace('T', ' ')} — {x['stage']}: {x['level'].replace('_', ' ')} ({x['confidence']:.2f}). {x['reason']}")
    lines.append("")
    lines.append("Scores are formula-based indicators of evidence strength, not probabilities.")
    return {"answer": "\n".join(lines), "refs": [_r("hypothesis", h.id)], "grounding": "deterministic"}


def _direct(db: Session, inv: M.Investigation | None, incs: list[str]) -> dict[str, Any]:
    scope = set(incs) or ({i.id for i in inv.incidents} if inv else set())
    rels = [r for r in db.scalars(select(M.Relationship).where(M.Relationship.nature == "observed")) if (not scope or {r.source_id, r.target_id} & scope) and r.verification_status != "rejected"]
    lines = ["Directly supported by evidence (observed, not inferred):", ""]
    for r in rels[:8]:
        obs = [f["label"] for f in r.features if f["kind"] == "observed"]
        lines.append(f"• {r.id}: {r.source_id} and {r.target_id} share {', '.join(obs[:2])}.")
    hs = [h for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "classification")) if not scope or set(h.incident_ids) & scope]
    for h in hs[:6]:
        obs = [s["text"] for s in h.stages.get("supporting", []) if s["kind"] in ("observed", "verification")]
        if obs:
            lines.append(f"• {h.incident_ids[0]}: " + " ".join(obs[:2]))
    lines += ["", "Everything else — campaign membership, intent, attribution — is inference and is labelled as such."]
    return {"answer": "\n".join(lines), "refs": _dedupe([_r("relationship", r.id) for r in rels[:8]] + [_r("hypothesis", h.id) for h in hs[:6]]), "grounding": "deterministic"}


def _summary(db: Session, inv: M.Investigation | None, incs: list[str]) -> dict[str, Any]:
    if inv is None:
        return {"answer": "Open an investigation (or name an incident) to summarise it.", "refs": [], "grounding": "deterministic"}
    ids = {i.id for i in inv.incidents}
    rels = [r for r in db.scalars(select(M.Relationship)) if {r.source_id, r.target_id} & ids]
    cons = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids]
    gaps = [g for g in db.scalars(select(M.EvidenceGap).where(M.EvidenceGap.status == "open")) if set(g.incident_ids) & ids]
    lines = [f"**{inv.id} — {inv.title}**", "", inv.conclusion, "",
             f"• Threat severity: {inv.severity} · Evidence confidence: {inv.confidence_level.replace('_', ' ')} · Completeness: {inv.completeness_level.replace('_', ' ')} (three separate measures).",
             f"• {len(ids)} incidents; {len(rels)} possible relationships ({sum(r.nature == 'observed' for r in rels)} directly observed, {sum(r.verification_status == 'rejected' for r in rels)} rejected by an analyst).",
             f"• {len(cons)} contradictions ({sum(c.status == 'unresolved' for c in cons)} unresolved); {len(gaps)} open evidence gaps ({sum(g.priority == 'high' for g in gaps)} high priority)."]
    if inv.is_synthetic:
        lines.append("• This is SYNTHETIC sample data.")
    return {"answer": "\n".join(lines), "refs": [_r("investigation", inv.id)], "grounding": "deterministic"}


def _timeline(db: Session, inv: M.Investigation | None, incs: list[str]) -> dict[str, Any]:
    from . import chronos
    if not inv:
        return {"answer": "Open an investigation to see its timeline.", "refs": [], "grounding": "deterministic"}
    evs = [e for e in chronos.events(db, inv.id) if e["type"] in ("incident_submitted", "relationship_proposed", "relationship_rejected", "contradiction_discovered", "human_review", "evidence_added")]
    if incs:
        evs = [e for e in evs if e["incident_id"] in incs or any(r["id"] in incs for r in e["refs"])]
    lines = ["Key moments:", ""] + [f"• {e['at'][:16].replace('T', ' ')} — {e['title']}" for e in evs[:14]]
    return {"answer": "\n".join(lines), "refs": [_r("timeline", inv.id, "Open timeline")], "grounding": "deterministic"}


def _status(db: Session, inv: M.Investigation | None) -> dict[str, Any]:
    if not inv:
        return {"answer": "Open an investigation to see its status.", "refs": [], "grounding": "deterministic"}
    hyps = _hyp_scope(db, inv, [], [])
    pending = [h for h in hyps if h.kind != "classification" and h.review_status == "pending"]
    lines = [f"{inv.id} is {inv.status.replace('_', ' ')}. {len(pending)} relationship/campaign hypotheses await human review."]
    lines += [f"• {h.id}: {h.statement} ({h.confidence_level.replace('_', ' ')})" for h in pending[:6]]
    return {"answer": "\n".join(lines), "refs": [_r("hypothesis", h.id) for h in pending[:6]], "grounding": "deterministic"}


def _severity(db: Session, inv: M.Investigation | None, incs: list[str]) -> dict[str, Any]:
    targets = [db.get(M.Incident, i) for i in incs] if incs else (inv.incidents if inv else [])
    targets = [t for t in targets if t]
    if not targets:
        return {"answer": "Name an incident to explain its severity.", "refs": [], "grounding": "deterministic"}
    lines = []
    for t in targets[:5]:
        drv = (t.analysis or {}).get("severity", {}).get("drivers", [])
        lines.append(f"• {t.id} — {t.severity}: " + " ".join(drv[:3]))
    lines.append("Severity is how serious it could be — not how confident OMNIS is.")
    return {"answer": "\n".join(lines), "refs": [_r("incident", t.id) for t in targets[:5]], "grounding": "deterministic"}


def _context(db: Session, inv: M.Investigation) -> tuple[dict[str, Any], set[str]]:
    ids = {i.id for i in inv.incidents}
    rels = [r for r in db.scalars(select(M.Relationship)) if {r.source_id, r.target_id} & ids]
    hyps = _hyp_scope(db, inv, [], [])
    ctx = {"investigation": {"id": inv.id, "title": inv.title, "conclusion": inv.conclusion},
           "incidents": [{"id": i.id, "title": i.title, "summary": i.summary} for i in inv.incidents],
           "relationships": [{"id": r.id, "pair": [r.source_id, r.target_id], "explanation": r.explanation, "confidence": r.confidence_level, "status": r.verification_status} for r in rels],
           "hypotheses": [{"id": h.id, "statement": h.statement, "conclusion": h.conclusion} for h in hyps]}
    allowed = ids | {r.id for r in rels} | {h.id for h in hyps} | {inv.id}
    return ctx, allowed


def _dedupe(refs: list[dict[str, str]]) -> list[dict[str, str]]:
    seen, out = set(), []
    for r in refs:
        k = (r["type"], r["id"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out
