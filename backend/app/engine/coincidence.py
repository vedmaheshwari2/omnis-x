"""Coincidence Detector — challenges apparent relationships.

Answers: what is similar, how meaningful (distinctive) it is, whether the evidence is independent,
whether it rests on one weak feature, whether timing matters, what contradicts it, and which
unrelated explanations remain plausible. It never automatically declares incidents connected or
coincidental; it explains its reasoning and lands on one of four assessments.
"""
from __future__ import annotations

from typing import Any

from .common import finding, ref

ASSESSMENTS = {
    "supported": "Supported relationship",
    "unresolved": "Unresolved relationship",
    "weak_possible": "Weak possible relationship",
    "insufficient_information": "Insufficient information",
}


def pair_contradictions(a: dict[str, Any], b: dict[str, Any], feats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fa, fb = a["fingerprint"], b["fingerprint"]
    out = []
    ba, bb = {x.lower() for x in fa["brand_references"]}, {x.lower() for x in fb["brand_references"]}
    if ba and bb and not ba & bb:
        out.append(finding("contradiction", f"{a['id']} claims to be from {', '.join(fa['brand_references'])}, while {b['id']} claims {', '.join(fb['brand_references'])}.",
                           [ref("dna", a["id"]), ref("dna", b["id"])], weight=0.15, code="different_brand"))
    if a["legit"] != b["legit"]:
        legit = a if a["legit"] else b
        out.append(finding("contradiction", f"{legit['id']} links only to the official domain and contains safety guidance, unlike the other incident.",
                           [ref("incident", legit["id"])], weight=0.25, code="legitimacy_mismatch"))
    sa, sb = set(fa["sensitive_requests"]), set(fb["sensitive_requests"])
    if sa and sb and not sa & sb:
        out.append(finding("contradiction", f"They request different things: {', '.join(sorted(sa))} vs {', '.join(sorted(sb))}.",
                           [ref("dna", a["id"]), ref("dna", b["id"])], weight=0.08, code="different_request"))
    if a["observed_at"] and b["observed_at"]:
        days = abs((a["observed_at"] - b["observed_at"]).days)
        if days > 30:
            out.append(finding("contradiction", f"They were observed {days} days apart.", [ref("timeline", a["id"]), ref("timeline", b["id"])], weight=0.1, code="time_gap"))
    shared_infra = any(f["family"] == "infrastructure" for f in feats)
    da, db_ = fa["url"]["registered_domains"], fb["url"]["registered_domains"]
    if da and db_ and not shared_infra:
        out.append(finding("contradiction", f"They use different, unconnected domains ({', '.join(da)} vs {', '.join(db_)}).",
                           [ref("dna", a["id"]), ref("dna", b["id"])], weight=0.06, code="different_infrastructure"))
    if fa["language"]["code"] != fb["language"]["code"] and "und" not in (fa["language"]["code"], fb["language"]["code"]):
        out.append(finding("contradiction", f"Different languages ({fa['language']['primary']} vs {fb['language']['primary']}). Weak: campaigns are often translated.",
                           [ref("dna", a["id"]), ref("dna", b["id"])], weight=0.03, code="different_language"))
    va, vb = fa["visual"], fb["visual"]
    if va.get("available") and vb.get("available") and not any(f["feature"] == "similar_visual" for f in feats):
        out.append(finding("contradiction", "Their visual layouts differ.", [ref("incident", a["id"]), ref("incident", b["id"])], weight=0.04, code="visual_difference"))
    return out


def alternatives(a: dict[str, Any], b: dict[str, Any], feats: list[dict[str, Any]], text: dict[str, Any], dna: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    infra = [f for f in feats if f["family"] == "infrastructure" and f["kind"] == "observed"]
    if text["cosine"] >= 0.18 and text["distinctive_share"] < 0.4:
        out.append({"explanation": "Coincidental similarity from common wording", "plausibility": "high" if not infra else "low",
                    "why": "Most of the shared wording is generic phrasing found in many unrelated scams and notices."})
    if dna["intent"] >= 0.7 and not infra:
        out.append({"explanation": "Common template or phishing kit used by unrelated actors", "plausibility": "moderate",
                    "why": "Similar intent and structure can come from widely circulated templates rather than a single operator."})
    if infra and all(f["distinctiveness"] < 0.6 for f in infra):
        out.append({"explanation": "Legitimate shared service", "plausibility": "high",
                    "why": "The shared indicator is a widely used platform or shortener used by many unrelated parties."})
    if text["cosine"] >= 0.9:
        out.append({"explanation": "The same message reported twice", "plausibility": "moderate",
                    "why": "Near-identical text may be one message forwarded or reported by different people; the two reports would not be independent evidence."})
    if a["legit"] or b["legit"]:
        out.append({"explanation": "Contextual coincidence around a legitimate event", "plausibility": "high",
                    "why": "One incident looks like a genuine notice. Scams often copy the timing and topic of real announcements, so topical overlap does not imply shared origin."})
    shared_brand = any(f["feature"] == "same_claimed_brand" for f in feats)
    if shared_brand and not infra:
        out.append({"explanation": "Unrelated actors impersonating the same organisation", "plausibility": "moderate",
                    "why": "Popular organisations are impersonated by many independent groups, especially around predictable events."})
    if len(a["unknowns"]) >= 4 or len(b["unknowns"]) >= 4:
        out.append({"explanation": "Incomplete evidence", "plausibility": "moderate",
                    "why": "Key attributes are unknown for at least one incident, so the comparison may be missing decisive differences or links."})
    return out


def assess(a: dict[str, Any], b: dict[str, Any], pf: dict[str, Any], contras: list[dict[str, Any]], alts: list[dict[str, Any]]) -> dict[str, Any]:
    feats, text, dna = pf["features"], pf["text"], pf["dna"]
    similar = [{"feature": f["label"], "kind": f["kind"], "family": f["family"]} for f in feats]
    distinct = []
    for f in feats:
        d = f["distinctiveness"]
        rating = "highly distinctive" if d >= 0.7 else "somewhat distinctive" if d >= 0.4 else "generic"
        distinct.append({"feature": f["label"], "rating": rating, "score": d, "why": f["explanation"]})
    for t in text.get("shared_terms", [])[:6]:
        distinct.append({"feature": f"Shared term “{t['term']}”", "rating": "generic" if t["distinctiveness"] != "distinctive" else "somewhat distinctive",
                         "score": 0.1 if t["distinctiveness"] != "distinctive" else 0.5, "why": t["reason"]})
    meaningful = [f for f in feats if f["distinctiveness"] >= 0.4 and f["kind"] in ("observed", "inferred")]
    observed_strong = [f for f in feats if f["kind"] == "observed" and f["distinctiveness"] >= 0.6]
    families = {f["family"] for f in meaningful}
    duplicate = text["cosine"] >= 0.9
    independence = {
        "independent_families": sorted(families),
        "concern": "The two reports may describe the same message, so they are not independent." if duplicate else
                   ("Wording and intent similarity are correlated and counted once." if {"content"} == families else None),
    }
    single_weak = len(meaningful) <= 1 and not observed_strong
    temporal = next((f for f in feats if f["feature"] == "temporal_proximity"), None)
    timing = {"close": bool(temporal), "hours": temporal.get("hours") if temporal else None,
              "matters": "Timing adds context only; it is never treated as a link on its own."}
    strong_contra = sum(c["weight"] for c in contras)
    high_alts = [x for x in alts if x["plausibility"] == "high"]
    thin = len(a["text"]) < 40 or len(b["text"]) < 40

    reasoning: list[str] = []
    if thin and not observed_strong:
        verdict = "insufficient_information"
        reasoning.append("At least one incident has too little content to compare meaningfully.")
    elif not feats:
        verdict = "insufficient_information"
        reasoning.append("No shared characteristics were found. That does not prove the incidents are unrelated — only that nothing in the evidence connects them.")
    elif observed_strong and strong_contra < 0.2 and not any(x["explanation"] == "Legitimate shared service" for x in high_alts):
        verdict = "supported"
        reasoning.append(f"Directly observed, distinctive shared evidence: {observed_strong[0]['label']}.")
    elif observed_strong:
        verdict = "unresolved"
        reasoning.append("There is distinctive shared evidence, but contradictions or plausible alternative explanations remain.")
    elif len(families) >= 2 and strong_contra < 0.25:
        verdict = "unresolved"
        reasoning.append(f"Several independent kinds of similarity ({', '.join(sorted(families))}) but no directly shared indicator.")
    else:
        verdict = "weak_possible"
        reasoning.append("The similarity rests on generic or weak features." if single_weak else "Similarities exist, but contradictions outweigh them.")
    if high_alts:
        reasoning.append("Highly plausible alternative: " + "; ".join(x["explanation"].lower() for x in high_alts) + ".")
    if contras:
        reasoning.append(f"{len(contras)} contradicting observation(s) weaken a connection.")
    connecting = [f["label"] for f in feats if f["kind"] == "observed" or (f["kind"] == "inferred" and f["distinctiveness"] >= 0.4)]
    return {
        "pair": [a["id"], b["id"]],
        "similarity": similar,
        "text_cosine": text["cosine"],
        "dna_overall": dna["overall"],
        "dna_intent": dna["intent"],
        "distinctiveness": distinct,
        "independence": independence,
        "single_weak_feature": single_weak,
        "timing": timing,
        "contradictions": contras,
        "alternative_explanations": alts,
        "relationship_evidence": connecting or ["Nothing distinctive connects these incidents."],
        "assessment": verdict,
        "assessment_label": ASSESSMENTS[verdict],
        "reasoning": reasoning,
    }
