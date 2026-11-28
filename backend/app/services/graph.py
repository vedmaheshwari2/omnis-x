"""Evidence-first intelligence graph. Every edge carries its type, nature, supporting and contradicting
evidence, confidence, source incidents, creation time, explanation and verification status."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M
from ..engine import nexus
from ..engine.common import CONFIDENCE_LEVELS

IND_NODE_TYPES = {"domain": "domain", "email": "indicator", "email_hash": "indicator", "phone_hash": "indicator", "wallet": "indicator", "reference_code": "indicator", "ip": "indicator", "url": "url"}


def build(db: Session, investigation_id: str | None = None, min_confidence: str = "very_low", include_rejected: bool = False,
          node_types: set[str] | None = None, include_urls: bool = False, ctx: Any = None) -> dict[str, Any]:
    incs = list(db.scalars(select(M.Incident).order_by(M.Incident.id)))
    if ctx is not None:
        incs = [i for i in incs if i.id in ctx.inc_ids]
    if investigation_id:
        incs = [i for i in incs if i.investigation_id == investigation_id]
    ids = {i.id for i in incs}
    node_types = node_types or {"incident", "domain", "brand", "indicator", "campaign", "source"}
    if include_urls:
        node_types.add("url")
    min_rank = CONFIDENCE_LEVELS.index(min_confidence) if min_confidence in CONFIDENCE_LEVELS else 0
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ids and r.target_id in ids]
    usable = [r for r in rels if (include_rejected or r.verification_status != "rejected") and CONFIDENCE_LEVELS.index(r.confidence_level) >= min_rank]
    cl = nexus.clusters([(r.source_id, r.target_id, r.confidence_score) for r in usable if r.verification_status != "rejected" and r.confidence_level != "very_low"], sorted(ids))
    cluster_of = {m: ci for ci, members in enumerate(cl["clusters"]) for m in members}
    for i in incs:
        nodes[i.id] = {"id": i.id, "type": "incident", "label": i.id, "title": i.title, "severity": i.severity, "confidence": i.confidence_level,
                       "category": i.detected_category, "source_type": i.source_type, "cluster": cluster_of.get(i.id), "isolated": i.id in cl["isolated"],
                       "centrality": cl["centrality"].get(i.id, 0), "is_synthetic": i.is_synthetic, "observed_at": i.observed_at.isoformat() if i.observed_at else None}
    for r in usable:
        edges.append({"id": r.id, "source": r.source_id, "target": r.target_id, "kind": "relationship", "rel_type": r.rel_type, "nature": r.nature,
                      "confidence_level": r.confidence_level, "confidence_score": r.confidence_score, "verification_status": r.verification_status,
                      "supporting": r.supporting, "contradicting": r.contradicting, "explanation": r.explanation, "source_incidents": [r.source_id, r.target_id],
                      "created_at": r.created_at.isoformat(), "style": "solid" if r.nature == "observed" else "dashed",
                      "unresolved": r.verification_status in ("unresolved", "marked_unresolved", "weak", "insufficient")})
    for i in incs:
        for ind in i.indicators:
            nt = IND_NODE_TYPES.get(ind.type)
            if nt is None or nt not in node_types:
                continue
            nid = f"{ind.type}:{ind.normalized}"
            if nid not in nodes:
                nodes[nid] = {"id": nid, "type": nt, "label": ind.value if len(ind.value) < 38 else ind.value[:36] + "…", "indicator_type": ind.type, "value": ind.value,
                              "official": bool((ind.details or {}).get("official_match")), "incidents": []}
            nodes[nid]["incidents"].append(i.id)
            edges.append({"id": f"ind-{ind.id}", "source": i.id, "target": nid, "kind": "contains", "rel_type": "contains_indicator", "nature": "observed",
                          "confidence_level": "observed", "verification_status": "observed",
                          "supporting": [{"text": f"{ind.type.replace('_', ' ').title()} {ind.value} extracted from {ind.evidence_id or 'evidence'} of {i.id}.", "kind": "observed",
                                          "refs": [{"type": "evidence", "id": ind.evidence_id, "label": ind.evidence_id}] if ind.evidence_id else []}],
                          "contradicting": [], "explanation": f"{i.id} contains this {ind.type.replace('_', ' ')} (directly observed in its evidence).",
                          "source_incidents": [i.id], "created_at": ind.created_at.isoformat(), "style": "solid", "unresolved": False})
        if "brand" in node_types and i.dna:
            for b in i.dna.fingerprint["brand_references"]:
                nid = f"brand:{b.lower()}"
                nodes.setdefault(nid, {"id": nid, "type": "brand", "label": b, "incidents": []})["incidents"].append(i.id)
                edges.append({"id": f"brand-{i.id}-{b.lower()}", "source": i.id, "target": nid, "kind": "claims", "rel_type": "same_claimed_brand", "nature": "observed",
                              "confidence_level": "observed", "verification_status": "claim (unverified)",
                              "supporting": [{"text": f"{i.id} references {b}.", "kind": "observed", "refs": [{"type": "dna", "id": i.id, "label": "DNA"}]}],
                              "contradicting": [], "explanation": f"{i.id} claims or references {b}. This records a claim — not a verified identity.",
                              "source_incidents": [i.id], "created_at": i.dna.created_at.isoformat(), "style": "dotted", "unresolved": False})
        if "source" in node_types:
            nid = f"source:{i.source_type}"
            nodes.setdefault(nid, {"id": nid, "type": "source", "label": i.source_type.upper(), "incidents": []})["incidents"].append(i.id)
            edges.append({"id": f"src-{i.id}", "source": nid, "target": i.id, "kind": "reported_via", "rel_type": "report_source", "nature": "observed",
                          "confidence_level": "observed", "verification_status": "observed", "supporting": [{"text": f"Reported as {i.source_type}.", "kind": "observed", "refs": []}],
                          "contradicting": [], "explanation": f"{i.id} was reported through the {i.source_type} channel.", "source_incidents": [i.id],
                          "created_at": i.submitted_at.isoformat(), "style": "dotted", "unresolved": False})
    if "campaign" in node_types:
        for h in db.scalars(select(M.Hypothesis).where(M.Hypothesis.kind == "campaign", M.Hypothesis.status != "superseded")):
            members = [m for m in h.incident_ids if m in ids]
            if not members:
                continue
            nodes[h.id] = {"id": h.id, "type": "campaign", "label": f"{h.id} · campaign?", "statement": h.statement, "confidence": h.confidence_level,
                           "review_status": h.review_status, "incidents": members}
            for m in members:
                edges.append({"id": f"camp-{h.id}-{m}", "source": h.id, "target": m, "kind": "hypothesis_member", "rel_type": "potential_association", "nature": "hypothesis",
                              "confidence_level": h.confidence_level, "verification_status": f"hypothesis ({h.review_status})",
                              "supporting": [{"text": s["text"], "kind": s["kind"], "refs": s.get("refs", [])} for s in h.stages.get("supporting", [])[:4]],
                              "contradicting": h.stages.get("contradicting", []), "explanation": f"{m} is a hypothesised member of {h.id}: {h.conclusion}",
                              "source_incidents": members, "created_at": h.created_at.isoformat(), "style": "hypothesis", "unresolved": True})
    # need-to-know: links into cases the caller cannot see become one redacted "external" node per case
    if ctx is not None:
        def ext_node(hidden_inc: str) -> str:
            inv = ctx.hidden_inc_inv.get(hidden_inc) or "triage"
            nid = f"ext:{inv}"
            nodes.setdefault(nid, {"id": nid, "type": "external", "label": f"{inv} · restricted", "investigation_id": None if inv == "triage" else inv,
                                   "statement": ctx.hidden.get(hidden_inc, "restricted"), "incidents": []})
            return nid
        for r in db.scalars(select(M.Relationship)):
            a_in, b_in = r.source_id in ids, r.target_id in ids
            if a_in == b_in or r.verification_status == "rejected":
                continue
            mine, other = (r.source_id, r.target_id) if a_in else (r.target_id, r.source_id)
            if other not in ctx.hidden:
                continue
            nid = ext_node(other)
            edges.append({"id": f"x-{r.id}", "source": mine, "target": nid, "kind": "external", "rel_type": r.rel_type, "nature": r.nature,
                          "confidence_level": r.confidence_level, "verification_status": "restricted", "supporting": [], "contradicting": [],
                          "explanation": f"A {'directly observed' if r.nature == 'observed' else 'inferred'} link exists between {mine} and an incident in {nodes[nid]['label'].split(' ·')[0]}. "
                                         "Its details belong to another team — request access to see them.",
                          "source_incidents": [mine], "created_at": r.created_at.isoformat(), "style": "dotted", "unresolved": True})
        hidden_ind: dict[str, set[str]] = {}
        for ind in db.scalars(select(M.Indicator).where(M.Indicator.incident_id.in_(list(ctx.hidden) or ["-"]))):
            hidden_ind.setdefault(f"{ind.type}:{ind.normalized}", set()).add(ind.incident_id)
        for nid0, node in list(nodes.items()):
            if node["type"] in ("domain", "indicator", "url") and nid0 in hidden_ind:
                for hid in sorted(hidden_ind[nid0])[:3]:
                    x = ext_node(hid)
                    eid = f"xm-{nid0}-{x}"
                    if any(e["id"] == eid for e in edges):
                        continue
                    edges.append({"id": eid, "source": nid0, "target": x, "kind": "external", "rel_type": "external_match", "nature": "observed",
                                  "confidence_level": "observed", "verification_status": "restricted", "supporting": [], "contradicting": [],
                                  "explanation": f"This indicator also appears in {nodes[x]['label'].split(' ·')[0]} ({ctx.hidden.get(hid, 'another team').split(' · ')[-1]}). Details are restricted — request access.",
                                  "source_incidents": [], "created_at": "", "style": "dotted", "unresolved": True})
    return {"nodes": list(nodes.values()), "edges": edges, "clusters": cl["clusters"], "isolated": cl["isolated"],
            "legend": {"solid": "Directly observed shared evidence", "dashed": "Inferred relationship (no directly shared indicator)",
                       "dotted": "Claim or reporting channel (not evidence of a link)", "hypothesis": "Unresolved campaign hypothesis"},
            "stats": {"incidents": len(incs), "relationships": len(usable), "rejected_hidden": 0 if include_rejected else sum(1 for r in rels if r.verification_status == "rejected")}}
