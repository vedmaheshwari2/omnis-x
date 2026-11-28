"""NEXUS — relationship discovery.

A relationship is only created when it can be explained. Every candidate pair is decomposed into
*features*, each with: kind (observed / inferred / derived), evidence family, strength,
distinctiveness, explanation and evidence references. Generic wording alone never creates an edge.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import networkx as nx

from .common import clamp, confidence_level, ref
from .sentinel import COMMON_SERVICES, SHORTENERS
from .similarity import TextIndex, dna_similarity, text_similarity
from .spectra import hamming

QUALITY = {"observed": 1.0, "inferred": 0.6, "derived": 0.3}
INDICATOR_DISTINCTIVENESS = {"url": 0.95, "domain": 0.9, "email": 0.85, "email_hash": 0.85, "phone_hash": 0.85,
                             "wallet": 0.95, "reference_code": 0.7, "ip": 0.8}
INDICATOR_LABEL = {"url": "URL", "domain": "domain", "email": "email address", "email_hash": "free-mail address (hashed)",
                   "phone_hash": "phone number (hashed)", "wallet": "payment wallet", "reference_code": "reference code", "ip": "IP address"}


def corpus_stats(ctxs: list[dict[str, Any]]) -> dict[str, Any]:
    ind_freq: dict[str, set[str]] = {}
    brand_freq: dict[str, set[str]] = {}
    for c in ctxs:
        for i in c["indicators"]:
            ind_freq.setdefault(f"{i['type']}:{i['normalized']}", set()).add(c["id"])
        for b in c["fingerprint"]["brand_references"]:
            brand_freq.setdefault(b.lower(), set()).add(c["id"])
    return {"n": len(ctxs), "indicator_freq": ind_freq, "brand_freq": brand_freq}


def pair_features(a: dict[str, Any], b: dict[str, Any], index: TextIndex, stats: dict[str, Any]) -> dict[str, Any]:
    fa, fb = a["fingerprint"], b["fingerprint"]
    feats: list[dict[str, Any]] = []
    n = max(stats["n"], 1)

    # 1) shared indicators — directly observed
    b_by_key = {f"{i['type']}:{i['normalized']}": i for i in b["indicators"]}
    seen = set()
    for ia in a["indicators"]:
        key = f"{ia['type']}:{ia['normalized']}"
        if key in seen or key not in b_by_key:
            continue
        seen.add(key)
        ib = b_by_key[key]
        dist = INDICATOR_DISTINCTIVENESS.get(ia["type"], 0.6)
        note = ""
        dom = ia["normalized"] if ia["type"] == "domain" else ia.get("details", {}).get("registered_domain", "")
        if dom in COMMON_SERVICES or dom in SHORTENERS:
            dist, note = 0.2, " The host is a widely used service or link shortener, so sharing it is weak evidence."
        share = len(stats["indicator_freq"].get(key, ())) / n
        if share > 0.6 and n >= 5:
            dist = min(dist, 0.5)
            note += f" It appears in {share:.0%} of all incidents."
        feats.append({
            "feature": "shared_indicator", "family": "infrastructure", "kind": "observed", "strength": 1.0, "distinctiveness": dist,
            "label": f"Shared {INDICATOR_LABEL.get(ia['type'], ia['type'])}: {ia['value']}",
            "explanation": f"The same {INDICATOR_LABEL.get(ia['type'], ia['type'])} was extracted from the evidence of both incidents.{note}",
            "refs": [ref("indicator", ia["id"], ia["value"]), ref("indicator", ib["id"], ib["value"]),
                     *[ref("evidence", e) for e in {ia.get("evidence_id"), ib.get("evidence_id")} if e]],
            "indicator_type": ia["type"], "indicator_key": key,
        })

    # 2) same look-alike target (different registered domains imitating the same official domain)
    la, lb = set(fa["url"]["lookalike_of"]), set(fb["url"]["lookalike_of"])
    common_target = la & lb
    if common_target and not (set(fa["url"]["registered_domains"]) & set(fb["url"]["registered_domains"])):
        feats.append({"feature": "same_lookalike_target", "family": "infrastructure", "kind": "inferred", "strength": 0.7, "distinctiveness": 0.45,
                      "label": f"Both use look-alike domains of {', '.join(sorted(common_target))}",
                      "explanation": "Different registered domains, but both imitate the same official domain. Many unrelated actors imitate popular domains, so this is only moderately distinctive.",
                      "refs": [ref("incident", a["id"]), ref("incident", b["id"])]})

    # 3) text similarity weighted by distinctiveness
    ts = text_similarity(index, a["id"], b["id"])
    distinctive_terms = [s["term"] for s in ts["shared_terms"] if s["distinctiveness"] == "distinctive"][:5]
    if ts["cosine"] >= 0.18:
        feats.append({"feature": "similar_content", "family": "content", "kind": "inferred", "strength": clamp(ts["cosine"] * 1.4),
                      "distinctiveness": round(clamp(ts["distinctive_share"]), 2),
                      "label": f"Similar wording (cosine {ts['cosine']:.2f})",
                      "explanation": (f"Distinctive shared terms: {', '.join(distinctive_terms)}." if distinctive_terms else "Shared terms are generic wording common to many unrelated messages."),
                      "refs": [ref("evidence", e) for e in (a["evidence_ids"][:1] + b["evidence_ids"][:1])], "text": ts})

    # 4) intent similarity (language-independent DNA)
    ds = dna_similarity(fa, fb)
    if ds["intent"] >= 0.7:
        feats.append({"feature": "semantic_similarity", "family": "content", "kind": "inferred", "strength": ds["intent"], "distinctiveness": 0.3,
                      "label": f"Similar intent pattern ({ds['intent']:.0%})",
                      "explanation": "Both ask the recipient to do similar things under a similar identity claim. Intent patterns are shared by many unrelated scams, so distinctiveness is limited.",
                      "refs": [ref("dna", a["id"]), ref("dna", b["id"])]})

    # 5) visual similarity
    va, vb = fa["visual"], fb["visual"]
    if va.get("available") and vb.get("available"):
        hd = hamming(va.get("perceptual_hash") or "", vb.get("perceptual_hash") or "")
        if hd <= 14:
            feats.append({"feature": "similar_visual", "family": "visual", "kind": "inferred", "strength": clamp(1 - hd / 24), "distinctiveness": 0.6 if hd <= 8 else 0.4,
                          "label": f"Similar visual appearance (hash distance {hd})", "explanation": "Perceptual hashes of the images are close, meaning the layouts look alike.",
                          "refs": [ref("evidence", e) for e in (a["image_evidence_ids"][:1] + b["image_evidence_ids"][:1])], "hamming": hd})

    # 6) same claimed brand — weak on its own
    shared_brands = {x.lower() for x in fa["brand_references"]} & {x.lower() for x in fb["brand_references"]}
    if shared_brands:
        bshare = max(len(stats["brand_freq"].get(x, ())) for x in shared_brands) / n
        feats.append({"feature": "same_claimed_brand", "family": "identity", "kind": "derived", "strength": 1.0, "distinctiveness": round(clamp(0.5 - 0.4 * bshare, 0.1, 0.5), 2),
                      "label": f"Same claimed organisation: {', '.join(sorted(shared_brands)).title()}",
                      "explanation": f"Both reference the same organisation ({bshare:.0%} of incidents do). Impersonating a popular brand is common, so this alone does not connect incidents.",
                      "refs": [ref("dna", a["id"]), ref("dna", b["id"])]})

    # 7) temporal proximity — context only, never sufficient
    if a["observed_at"] and b["observed_at"]:
        hours = abs((a["observed_at"] - b["observed_at"]).total_seconds()) / 3600
        if hours <= 72:
            feats.append({"feature": "temporal_proximity", "family": "temporal", "kind": "derived", "strength": 1 - hours / 96, "distinctiveness": 0.15,
                          "label": f"Observed {hours:.0f} hours apart", "explanation": "Close in time. Timing alone is weak evidence because many campaigns and legitimate notices cluster around the same events.",
                          "refs": [ref("timeline", a["id"]), ref("timeline", b["id"])], "hours": round(hours, 1)})
    return {"features": feats, "text": ts, "dna": ds}


def decide(features: list[dict[str, Any]]) -> dict[str, Any]:
    observed = [f for f in features if f["kind"] == "observed" and f["distinctiveness"] >= 0.6]
    inferred = [f for f in features if f["kind"] == "inferred"]
    inf_families = {f["family"] for f in inferred if f["strength"] * f["distinctiveness"] >= 0.12}
    inf_score = sum(f["strength"] * f["distinctiveness"] for f in inferred)
    strong_single = any((f["feature"] == "similar_visual" and f.get("hamming", 64) <= 6) or
                        (f["feature"] == "similar_content" and f["strength"] >= 0.75 and f["distinctiveness"] >= 0.5) for f in inferred)
    if observed:
        best = max(observed, key=lambda f: f["distinctiveness"])
        return {"create": True, "nature": "observed", "rel_type": "shared_indicator", "primary": best["label"]}
    if (len(inf_families) >= 2 and inf_score >= 0.45) or strong_single:
        best = max(inferred, key=lambda f: f["strength"] * f["distinctiveness"])
        return {"create": True, "nature": "inferred", "rel_type": best["feature"], "primary": best["label"]}
    reason = "No distinctive shared evidence."
    if any(f["feature"] == "similar_content" for f in features) and not inf_families:
        reason = "Wording is similar, but the shared terms are generic — not enough to propose a relationship."
    elif any(f["feature"] in ("same_claimed_brand", "temporal_proximity") for f in features) and not inf_families:
        reason = "Only weak contextual overlap (same claimed brand and/or timing)."
    return {"create": False, "reason": reason}


def score(features: list[dict[str, Any]], contradictions: list[dict[str, Any]], alternatives: list[dict[str, Any]],
          human_verified: bool = False) -> dict[str, Any]:
    """Formula-based confidence. NOT a probability. Returns the score and a transparent breakdown."""
    fam_best: dict[str, float] = {}
    for f in features:
        c = QUALITY[f["kind"]] * f["strength"] * f["distinctiveness"]
        fam_best[f["family"]] = max(fam_best.get(f["family"], 0.0), c)
    prod = 1.0
    for c in fam_best.values():
        prod *= (1 - 0.7 * c)  # one family alone can never exceed 0.7
    support = 1 - prod
    independent = [k for k, c in fam_best.items() if c >= 0.12]
    contra_pen = min(0.5, sum(c.get("weight", 0.05) for c in contradictions))
    alt_pen = min(0.2, sum({"high": 0.1, "moderate": 0.05, "low": 0.0}[a["plausibility"]] for a in alternatives))
    has_observed = any(f["kind"] == "observed" and f["distinctiveness"] >= 0.6 for f in features)
    cap = 0.92 if human_verified else 0.78  # unverified machine assessments never reach "very high"
    if not has_observed:
        cap = min(cap, 0.7 if len(independent) >= 3 else 0.55)
    initial = min(cap, support)
    final = clamp(min(cap, support - contra_pen - alt_pen))
    used = [f for f in features if QUALITY[f["kind"]] * f["strength"] * f["distinctiveness"] > 0]
    return {
        "initial": round(initial, 3), "score": round(final, 3), "level": confidence_level(final), "initial_level": confidence_level(initial),
        "factors": {
            "evidence_quality": round(sum(QUALITY[f["kind"]] for f in used) / len(used), 2) if used else 0.0,
            "independence": len(independent), "independent_families": independent,
            "relevance": round(sum(f["distinctiveness"] for f in used) / len(used), 2) if used else 0.0,
            "consistency": round(1 - contra_pen * 2, 2), "contradiction_penalty": round(contra_pen, 2), "alternative_penalty": round(alt_pen, 2),
            "cap": cap, "cap_reason": "human verification raises the ceiling" if human_verified else ("no directly observed shared evidence" if not has_observed else "unverified assessments are capped"),
        },
    }


def explanation_for(a_id: str, b_id: str, features: list[dict[str, Any]], nature: str) -> str:
    strong = sorted(features, key=lambda f: QUALITY[f["kind"]] * f["strength"] * f["distinctiveness"], reverse=True)[:3]
    lead = "directly observed shared evidence" if nature == "observed" else "inferred similarity (no directly shared indicator)"
    return f"{a_id} and {b_id} are linked by {lead}: " + "; ".join(f["label"] for f in strong) + "."


def clusters(edges: list[tuple[str, str, float]], nodes: list[str]) -> dict[str, Any]:
    g = nx.Graph()
    g.add_nodes_from(nodes)
    for a, b, w in edges:
        g.add_edge(a, b, weight=w)
    comps = [sorted(c) for c in nx.connected_components(g) if len(c) >= 2]
    comps.sort(key=len, reverse=True)
    isolated = sorted(nx.isolates(g))
    centrality = nx.degree_centrality(g) if len(g) > 1 else {}
    return {"clusters": comps, "isolated": isolated, "centrality": {k: round(v, 3) for k, v in centrality.items()},
            "density": {i: round(nx.density(g.subgraph(c)), 2) for i, c in enumerate(comps)}}


def hours_between(a: datetime | None, b: datetime | None) -> float | None:
    if not a or not b:
        return None
    return abs((a - b).total_seconds()) / 3600
