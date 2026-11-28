"""VERITAS — the Self-Challenging Intelligence Engine.

Nine explicit stages for every hypothesis:
 1 Observation  2 Hypothesis  3 Supporting evidence  4 Contradicting evidence  5 Alternative explanations
 6 Missing evidence  7 Confidence  8 Conclusion  9 Human review

The engine first scores a hypothesis on supporting evidence only (the *initial* assessment), then
actively challenges it with contradictions and alternatives (the *challenged* assessment). Both are
kept in the hypothesis history so the revision is visible. Self-challenge reduces, but does not
eliminate, the risk of error — it is not a guarantee of accuracy.
"""
from __future__ import annotations

from typing import Any

from .common import CONFIDENCE_NOTE, clamp, confidence_level, finding, ref

CATEGORY_LABELS = {
    "credential_phishing": "credential-phishing attempt",
    "delivery_fee_scam": "delivery-fee scam",
    "advance_fee_or_financial_fraud": "financial-details / advance-fee fraud attempt",
    "callback_scam": "callback (voice) scam",
    "impersonation": "impersonation attempt",
    "payment_fraud": "payment-fraud attempt",
    "suspicious_link": "suspicious link message",
    "likely_legitimate_notice": "legitimate notice",
    "unclassified": "unclassified message",
}

REL_CONCLUSIONS = {
    "very_low": "There is currently no adequate basis to treat {a} and {b} as related.",
    "low": "A relationship between {a} and {b} is possible but only weakly supported; it should not be relied on.",
    "moderate": "The evidence is consistent with {a} and {b} being related, but does not establish it; alternative explanations remain plausible.",
    "high": "Multiple independent observations support a relationship between {a} and {b}. This remains an assessment pending human verification.",
    "very_high": "Strong, independent evidence supports a relationship between {a} and {b}. Human verification is still recommended before acting on it.",
}
CLS_HEDGE = {"very_low": "cannot currently be classified with any confidence as a", "low": "may be a", "moderate": "is possibly a",
             "high": "is likely a", "very_high": "is very likely a"}
CAMPAIGN_CONCLUSIONS = {
    "very_low": "There is no adequate basis to treat {ids} as one campaign.",
    "low": "{ids} could belong to a common campaign, but support is weak.",
    "moderate": "{ids} show linked characteristics consistent with a common campaign; this is not established and independent actors remain plausible.",
    "high": "Linked infrastructure and content support the hypothesis that {ids} belong to a common campaign, pending human verification.",
    "very_high": "Strong linked evidence supports {ids} being part of a common campaign. Verify before attribution.",
}


def _a(label: str) -> str:
    return ("an " if label[:1].lower() in "aeiou" else "a ") + label


def _noisy_or(weights: list[float]) -> float:
    p = 1.0
    for w in weights:
        p *= (1 - clamp(w))
    return 1 - p


# ------------------------------------------------------------------ classification hypotheses
def classify_incident(ctx: dict[str, Any], lingua: dict[str, Any], urls: list[dict[str, Any]], metas: list[dict[str, Any]],
                      category: str, category_why: list[str], references: list[dict[str, Any]], human_verified: bool = False,
                      confirmation: dict[str, Any] | None = None) -> dict[str, Any]:
    iid = ctx["id"]
    obs: list[dict[str, Any]] = []
    malicious: list[dict[str, Any]] = []
    legit: list[dict[str, Any]] = []

    for u in urls:
        obs.append(finding("observed", f"Contains URL {u['defanged']} (registered domain {u['registered_domain']}).", [ref("indicator", u.get("indicator_id", u["registered_domain"]), u["defanged"])]))
        for o in u["observations"]:
            if o["code"] == "lookalike":
                malicious.append(finding("derived", o["text"], [ref("indicator", u.get("indicator_id", u["registered_domain"]), u["defanged"])], weight=0.3))
            elif o["code"] == "official_domain":
                legit.append(finding("derived", o["text"], [ref("indicator", u.get("indicator_id", u["registered_domain"]), u["defanged"])], weight=0.35))
            elif o["code"] in ("ip_host", "punycode", "userinfo", "brand_in_subdomain"):
                malicious.append(finding("observed", o["text"], [], weight=0.15))
        if u["structural_risk"] >= 0.4 and not u["official_match"]:
            malicious.append(finding("derived", f"URL structure risk {u['structural_risk']:.2f} (lure keywords, hyphenation, look-alike patterns).", [], weight=0.1))
    claimed = [b["name"] for b in lingua["brands"]]
    for r in references:
        if r["name"] in claimed and urls and not any(u["official_match"] for u in urls):
            malicious.append(finding("derived", f"Claims to be {r['name']} but none of its links use the official domains supplied for {r['name']} ({', '.join(r['official_domains'])}).",
                                     [ref("reference", r["id"], r["name"])], weight=0.2))
        for pol in r.get("communication_policies", []):
            low = pol.lower()
            if ("password" in low and "password" in lingua["sensitive_requests"]) or ("otp" in low and "otp" in lingua["sensitive_requests"]):
                if r["name"] in claimed:
                    malicious.append(finding("derived", f"Request conflicts with {r['name']}'s stated policy: “{pol}”.", [ref("reference", r["id"], r["name"])], weight=0.25))
    sens = lingua["sensitive_requests"]
    if sens:
        terms = sorted({t for k in sens for t in lingua["sensitive_evidence"][k]})
        obs.append(finding("observed", f"Requests sensitive information: {', '.join(sens)} (matched: {', '.join(terms[:4])}).", []))
        w = 0.35 if set(sens) & {"password", "otp", "bank_details"} else 0.2
        malicious.append(finding("observed", f"Asks for {', '.join(sens)}.", [], weight=w))
    if lingua["urgency"]["level"] in ("medium", "high"):
        obs.append(finding("observed", f"Urgency language: {', '.join(lingua['urgency']['triggers'][:4])}.", []))
        malicious.append(finding("observed", "Uses time pressure.", [], weight=0.15 if lingua["urgency"]["level"] == "high" else 0.08))
    cta_set = set(lingua["calls_to_action"])
    if lingua["communication_type"] == "account_security" and cta_set & {"click_link", "verify_account", "scan_qr"} and urls:
        malicious.append(finding("derived", "Account-security warning that directs the recipient to verify through a link — a common credential-harvesting pattern.", [], weight=0.2))
    if "call_number" in cta_set and lingua["urgency"]["level"] != "none":
        malicious.append(finding("derived", "Pressures the recipient to phone a number urgently and confirm personal details.", [], weight=0.2))
    if (lingua["communication_type"] == "delivery_notice" or lingua["identity_type"] == "delivery_service") and ("payment" in sens or "make_payment" in cta_set):
        malicious.append(finding("derived", "Unexpected delivery notice requesting a small fee through a link — a common delivery-scam pattern.", [], weight=0.2))
    if lingua["structure"]["greeting"] == "generic":
        malicious.append(finding("observed", "Generic greeting rather than the recipient's name.", [], weight=0.05))
    if lingua["calls_to_action"]:
        obs.append(finding("observed", f"Asks the recipient to: {', '.join(a.replace('_', ' ') for a in lingua['calls_to_action'])}.", []))
    if lingua["structure"]["signature"]:
        obs.append(finding("observed", f"Signed as “{lingua['structure']['signature']}”.", []))
    if lingua["reassurance"]:
        legit.append(finding("observed", f"Contains safety guidance: “{lingua['reassurance'][0]}”.", [], weight=0.2))
    if not urls and not lingua["calls_to_action"]:
        legit.append(finding("observed", "Contains no link and asks for no action.", [], weight=0.15))
    for m in metas:
        if m.get("kind") == "email":
            fd = m.get("from_address", "").split("@")[-1].lower()
            rd = m.get("reply_to", "").split("@")[-1].lower()
            if m.get("from_address"):
                obs.append(finding("observed", f"Email From domain: {fd}.", [ref("evidence", m["evidence_id"])]))
            if rd and fd and rd != fd:
                malicious.append(finding("observed", f"Reply-To domain ({rd}) differs from the From domain ({fd}).", [ref("evidence", m["evidence_id"])], weight=0.2))
            auth = m.get("authentication") or {}
            if auth and all(v == "pass" for v in auth.values()):
                legit.append(finding("observed", f"Email authentication results passed ({', '.join(auth)}).", [ref("evidence", m["evidence_id"])], weight=0.25))
            elif auth and any(v in ("fail", "softfail") for v in auth.values()):
                malicious.append(finding("observed", f"Email authentication failed ({', '.join(f'{k}={v}' for k, v in auth.items())}).", [ref("evidence", m["evidence_id"])], weight=0.25))
        if m.get("kind") == "pdf" and m.get("active_content_markers"):
            malicious.append(finding("observed", f"PDF contains active-content markers ({', '.join(m['active_content_markers'])}); not executed.", [ref("evidence", m["evidence_id"])], weight=0.15))
        if m.get("qr_payloads"):
            obs.append(finding("observed", f"QR code decodes to: {', '.join(m['qr_payloads'])[:120]}", [ref("evidence", m["evidence_id"])]))
        if m.get("ocr", {}).get("available"):
            obs.append(finding("observed", f"Text was read from the image by OCR (mean confidence {m['ocr'].get('confidence', 0):.0%}).", [ref("evidence", m["evidence_id"])]))

    if confirmation and confirmation.get("outcome") in ("confirmed_sent", "confirmed_not_sent"):
        org = claimed[0] if claimed else "the claimed organisation"
        txt = f"Independent confirmation recorded ({confirmation.get('gap_id')}): {org} {'confirmed it sent' if confirmation['outcome'] == 'confirmed_sent' else 'stated it did not send'} this message. {confirmation.get('note', '')}".strip()
        f_ = finding("verification", txt, [ref("gap", confirmation.get("gap_id", ""))], weight=0.6)
        (legit if confirmation["outcome"] == "confirmed_sent" else malicious).append(f_)
        human_verified = True
    is_legit_hyp = category == "likely_legitimate_notice"
    label = CATEGORY_LABELS.get(category, category)
    brand = f" claiming to be from {claimed[0]}" if claimed and not is_legit_hyp else (f" from {claimed[0]}" if claimed else "")
    statement = f"{iid} is {_a(label)}{brand}." if category != "unclassified" else f"{iid} is a malicious or deceptive message."
    supporting = legit if is_legit_hyp else malicious
    contradicting = [dict(f, kind="contradiction") for f in (malicious if is_legit_hyp else legit)]

    alts: list[dict[str, Any]] = []
    if not is_legit_hyp:
        official = any(u["official_match"] for u in urls)
        alts.append({"explanation": "Legitimate message from the claimed organisation", "plausibility": "high" if official else "low" if malicious and any(f["weight"] >= 0.3 for f in malicious) else "moderate",
                     "why": "Real organisations also send urgent account notices; only verification through an official channel can rule this out."})
        alts.append({"explanation": "Authorised security-awareness simulation", "plausibility": "low",
                     "why": "Organisations sometimes run phishing simulations that look exactly like this."})
        if lingua["communication_type"] in ("prize_or_offer", "announcement"):
            alts.append({"explanation": "Aggressive marketing rather than fraud", "plausibility": "moderate", "why": "Promotional messages use similar urgency and reward framing."})
    else:
        alts.append({"explanation": "Spoofed copy of a real notice", "plausibility": "low" if legit else "moderate",
                     "why": "Attackers copy genuine notices; sender authentication data would help rule this out."})
    if len(ctx["text"]) < 60:
        alts.append({"explanation": "Too little content to judge", "plausibility": "moderate", "why": "Short messages lack the context needed for a reliable classification."})

    missing = classification_gaps(ctx, urls, metas, claimed, references, category)

    if category not in ("unclassified", "likely_legitimate_notice"):
        supporting.append(finding("derived", f"Matches the rule-based pattern for {_a(label)}: {'; '.join(category_why)}.", [], weight=0.12))
    w_sup = [f["weight"] for f in supporting]
    w_con = [f["weight"] for f in contradicting]
    initial = _noisy_or(w_sup)
    contra_pen = min(0.5, sum(w_con))
    alt_pen = min(0.2, sum({"high": 0.12, "moderate": 0.05, "low": 0.0}[a["plausibility"]] for a in alts))
    cap = 0.92 if human_verified else 0.78  # unverified machine assessments never reach "very high"
    if len(ctx["text"]) < 40:
        cap = min(cap, 0.4)
    if category == "unclassified":
        cap = min(cap, 0.3)
    initial = min(cap, initial)
    final = clamp(min(cap, initial - contra_pen - alt_pen))
    lvl = confidence_level(final)
    conclusion = f"{iid} {CLS_HEDGE[lvl]} {label}" + (brand if category != "unclassified" else "") + "."
    if human_verified and lvl in ("high", "very_high"):
        conclusion += " Supported by an independent human-recorded confirmation."
    if lvl == "very_low":
        conclusion = f"{iid} cannot currently be classified with confidence; evidence is insufficient or conflicting."
    interpretations = [finding("interpretation", f"Classification rule: {'; '.join(category_why)}.", [])]
    return {
        "kind": "classification", "subject_key": f"cls:{iid}", "incident_ids": [iid], "statement": statement, "category": category,
        "stages": {
            "observation": obs, "interpretation": interpretations, "hypothesis": statement, "supporting": supporting,
            "contradicting": contradicting, "alternatives": alts, "missing": missing,
            "confidence": {"initial": round(initial, 3), "score": round(final, 3), "level": lvl, "initial_level": confidence_level(initial),
                           "factors": {"supporting_weight": round(initial, 2), "contradiction_penalty": round(contra_pen, 2), "alternative_penalty": round(alt_pen, 2), "cap": cap},
                           "note": CONFIDENCE_NOTE},
            "conclusion": conclusion,
        },
        "initial_conclusion": (f"{iid} {CLS_HEDGE[confidence_level(initial)]} {label}{brand if category != 'unclassified' else ''}." if confidence_level(initial) != "very_low" else f"{iid} cannot currently be classified with confidence."),
        "score": round(final, 3), "level": lvl, "initial": round(initial, 3), "conclusion": conclusion,
    }


def classification_gaps(ctx: dict[str, Any], urls: list[dict[str, Any]], metas: list[dict[str, Any]], claimed: list[str], references: list[dict[str, Any]], category: str = "") -> list[dict[str, Any]]:
    iid = ctx["id"]
    gaps = []
    emails = [m for m in metas if m.get("kind") == "email"]
    if ctx["source_type"] == "email" and not any(m.get("headers_complete") for m in emails):
        gaps.append({"key": f"headers:{iid}", "title": f"Full original email headers for {iid}",
                     "why": "SPF/DKIM/DMARC results and the Received chain distinguish a spoofed sender from a genuine one.",
                     "next_step": "Ask the recipient to export the original message (\"Show original\" / \"View source\") and attach it. Do not click any links in the message.",
                     "power": 0.9})
    if claimed:
        gaps.append({"key": f"confirm:{iid}", "title": f"Independent confirmation from {claimed[0]} that it did (or did not) send {iid}",
                     "why": "This could determine whether the message came from the claimed organisation or an unrelated source.",
                     "next_step": f"Contact {claimed[0]} through a channel you already know is official (its known website or published helpline) — never via contact details in the message.",
                     "power": 1.0})
        if not any(r["name"].lower() == claimed[0].lower() or claimed[0].lower() in [a.lower() for a in r.get("aliases", [])] for r in references):
            gaps.append({"key": f"reference:{claimed[0].lower()}", "title": f"Official reference details for {claimed[0]} (domains, sender addresses, policies)",
                         "why": "Without reference identity data OMNIS cannot check whether domains and contacts match the real organisation.",
                         "next_step": "Add a reference identity from the organisation's own published information (Investigation Lab → Doppelgänger).",
                         "power": 0.7})
    rdap_done = {m.get("domain") for m in metas if m.get("origin") == "RDAP"}
    for u in urls[:2]:
        if not u["official_match"] and u["registered_domain"] not in rdap_done:
            gaps.append({"key": f"registration:{u['registered_domain']}", "title": f"Registration date and registrar of {u['registered_domain']}",
                         "why": "A domain registered days before the message is a strong signal; a long-established domain weakens the phishing hypothesis.",
                         "next_step": "Look the domain up in an RDAP/WHOIS service you are authorised to use. OMNIS does not contact the domain.",
                         "power": 0.6})
            gaps.append({"key": f"reputation:{u['registered_domain']}", "title": f"External reputation data for {u['registered_domain']}",
                         "why": "Independent blocklist or reputation data would corroborate or weaken the structural analysis.",
                         "next_step": "Check a reputation service your organisation uses and record the result as a note. Do not visit the site.",
                         "power": 0.5})
    if not any(m.get("kind") in ("image", "screenshot", "qr") for m in metas) and ctx["source_type"] in ("sms", "email", "url"):
        gaps.append({"key": f"screenshot:{iid}", "title": f"Screenshot of {iid} as it was received",
                     "why": "Visual layout enables comparison with other incidents and with the real organisation's design.",
                     "next_step": "Ask the reporter for a screenshot (with personal details cropped or masked).",
                     "power": 0.35})
    if not ctx["observed_at"]:
        gaps.append({"key": f"time:{iid}", "title": f"When {iid} was received", "why": "Timing is needed to place the incident on the timeline and to judge temporal relationships.",
                     "next_step": "Ask the reporter for the received time shown on their device.", "power": 0.4})
    if category == "likely_legitimate_notice":
        return gaps
    gaps.append({"key": f"interaction:{iid}", "title": f"Whether any recipient of {iid} clicked, replied or submitted information",
                 "why": "Determines whether this is an attempted or an actual compromise — it changes impact, not classification.",
                 "next_step": "Ask recipients through your normal support channel; advise anyone who entered credentials to change them via the official site.",
                 "power": 0.3, "impact_only": True})
    return gaps


# ------------------------------------------------------------------ relationship hypotheses
def challenge_relationship(a_id: str, b_id: str, pf: dict[str, Any], contras: list[dict[str, Any]], alts: list[dict[str, Any]],
                           scored: dict[str, Any], coincidence: dict[str, Any], gaps: list[dict[str, Any]]) -> dict[str, Any]:
    feats = pf["features"]
    statement = f"{a_id} and {b_id} may be related."
    observations = [finding("observed" if f["kind"] == "observed" else "derived", f["label"] + ".", f["refs"]) for f in feats]
    supporting = [finding("observed" if f["kind"] == "observed" else "interpretation" if f["kind"] == "inferred" else "derived",
                          f"{f['label']}. {f['explanation']}", f["refs"], weight=round(f["strength"] * f["distinctiveness"], 2),
                          distinctiveness=f["distinctiveness"], family=f["family"]) for f in feats]
    lvl, ilvl = scored["level"], scored["initial_level"]
    conclusion = REL_CONCLUSIONS[lvl].format(a=a_id, b=b_id)
    return {
        "kind": "relationship", "subject_key": f"rel:{a_id}:{b_id}", "incident_ids": [a_id, b_id], "statement": statement,
        "stages": {
            "observation": observations, "hypothesis": statement, "supporting": supporting, "contradicting": contras,
            "alternatives": alts, "missing": gaps,
            "confidence": {**scored, "note": CONFIDENCE_NOTE}, "conclusion": conclusion,
            "coincidence": {"assessment": coincidence["assessment"], "label": coincidence["assessment_label"], "reasoning": coincidence["reasoning"]},
        },
        "initial_conclusion": REL_CONCLUSIONS[ilvl].format(a=a_id, b=b_id),
        "score": scored["score"], "level": lvl, "initial": scored["initial"], "conclusion": conclusion,
    }


def relationship_gaps(a: dict[str, Any], b: dict[str, Any], feats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    gaps = []
    infra = any(f["family"] == "infrastructure" and f["kind"] == "observed" for f in feats)
    doms = sorted(set(a["fingerprint"]["url"]["registered_domains"]) | set(b["fingerprint"]["url"]["registered_domains"]))
    if not infra and doms:
        gaps.append({"key": f"infra:{a['id']}:{b['id']}", "title": f"Hosting / registration details for {', '.join(doms)}",
                     "why": f"Shared registrant, registration time or hosting would distinguish one operator from unrelated actors for {a['id']} and {b['id']}.",
                     "next_step": "Use an authorised RDAP/WHOIS or passive-DNS service and record the findings as evidence. Do not contact the domains.", "power": 0.85})
    if infra:
        return gaps
    gaps.append({"key": f"recipients:{a['id']}:{b['id']}", "title": f"Whether {a['id']} and {b['id']} reached the same recipient group",
                 "why": "A shared target list would support a common operator; different audiences would weaken it.",
                 "next_step": "Compare which mailing lists, cohorts or phone ranges received each message (aggregate counts only).", "power": 0.5})
    return gaps


# ------------------------------------------------------------------ campaign hypotheses
def challenge_campaign(members: list[str], edges: list[dict[str, Any]], ctxs: dict[str, dict[str, Any]], density: float) -> dict[str, Any]:
    ids = ", ".join(members)
    brands = sorted({b for m in members for b in ctxs[m]["fingerprint"]["brand_references"]})
    statement = f"{ids} may belong to a single coordinated campaign" + (f" impersonating {brands[0]}." if brands else ".")
    obs_edges = [e for e in edges if e["nature"] == "observed"]
    supporting = [finding("observed" if e["nature"] == "observed" else "interpretation",
                          f"{e['source_id']} ↔ {e['target_id']}: {e['explanation']}", [ref("relationship", e["id"])], weight=e["confidence_score"]) for e in edges]
    contradicting = []
    langs = sorted({ctxs[m]["fingerprint"]["language"]["primary"] for m in members})
    if len(langs) > 1:
        contradicting.append(finding("contradiction", f"Members use different languages ({', '.join(langs)}). Weak: translated variants are common.", [], weight=0.03))
    doms = sorted({d for m in members for d in ctxs[m]["fingerprint"]["url"]["registered_domains"]})
    if len(doms) > 1:
        contradicting.append(finding("contradiction", f"Members use {len(doms)} different registered domains ({', '.join(doms)}).", [], weight=0.06))
    weak = [e for e in edges if e["confidence_level"] in ("very_low", "low")]
    if weak:
        contradicting.append(finding("contradiction", f"{len(weak)} of the {len(edges)} links in this cluster are weakly supported.", [ref("relationship", e["id"]) for e in weak], weight=0.05 * len(weak)))
    unresolved = [e for e in edges if e["verification_status"] in ("unresolved", "challenged")]
    alts = [{"explanation": "Several unrelated actors impersonating the same organisation at a predictable time", "plausibility": "moderate" if obs_edges else "high",
             "why": "High-interest periods (exam registration, tax deadlines, sales) attract many independent impersonators."},
            {"explanation": "A shared phishing kit used by different operators", "plausibility": "moderate",
             "why": "Kits reuse wording and layouts; shared infrastructure is a stronger sign of a single operator than shared content."}]
    missing = [{"key": f"campaign-infra:{members[0]}", "title": f"Infrastructure overlap across the cluster containing {members[0]}",
                "why": "Registration and hosting data for all member domains would test whether one operator is behind them.",
                "next_step": "Collect authorised RDAP/WHOIS and passive-DNS results for each member domain.", "power": 0.9}]
    base = sum(e["confidence_score"] for e in edges) / len(edges) if edges else 0
    initial = clamp(base * (0.6 + 0.4 * density) + (0.1 if len(obs_edges) >= 2 else 0))
    contra_pen = min(0.4, sum(c["weight"] for c in contradicting))
    alt_pen = min(0.15, sum({"high": 0.1, "moderate": 0.04, "low": 0}[a["plausibility"]] for a in alts))
    cap = 0.8 if obs_edges else 0.55
    initial = min(cap, initial)
    final = clamp(min(cap, initial - contra_pen - alt_pen))
    lvl = confidence_level(final)
    return {
        "kind": "campaign", "subject_key": "camp:" + "|".join(members[:1]), "incident_ids": members, "statement": statement,
        "stages": {"observation": [finding("derived", f"Cluster of {len(members)} incidents connected by {len(edges)} relationships ({len(obs_edges)} directly observed), density {density:.2f}.", [])],
                   "hypothesis": statement, "supporting": supporting, "contradicting": contradicting, "alternatives": alts, "missing": missing,
                   "confidence": {"initial": round(initial, 3), "score": round(final, 3), "level": lvl, "initial_level": confidence_level(initial),
                                  "factors": {"mean_edge_confidence": round(base, 2), "density": density, "observed_links": len(obs_edges), "contradiction_penalty": round(contra_pen, 2), "alternative_penalty": round(alt_pen, 2), "cap": cap},
                                  "note": CONFIDENCE_NOTE},
                   "conclusion": CAMPAIGN_CONCLUSIONS[lvl].format(ids=ids), "unresolved_links": [e["id"] for e in unresolved]},
        "initial_conclusion": CAMPAIGN_CONCLUSIONS[confidence_level(initial)].format(ids=ids),
        "score": round(final, 3), "level": lvl, "initial": round(initial, 3), "conclusion": CAMPAIGN_CONCLUSIONS[lvl].format(ids=ids),
    }


# ------------------------------------------------------------------ severity & completeness
def assess_severity(lingua: dict[str, Any], urls: list[dict[str, Any]], category: str, related: int, text_len: int) -> dict[str, Any]:
    """Potential seriousness only — independent of how confident OMNIS is."""
    if text_len < 15 and not urls:
        return {"level": "unassessed", "drivers": ["Not enough content to assess potential seriousness."], "points": 0}
    pts, drivers = 0, []
    sens = set(lingua["sensitive_requests"])
    cred = sens & {"password", "otp"}
    fin = sens & {"bank_details", "payment"}
    if cred:
        pts += 3; drivers.append(f"Requests {', '.join(sorted(cred))} — could enable account takeover.")
    if sens & {"bank_details", "identity_documents"}:
        pts += 2 if not cred else 1; drivers.append(f"Requests {', '.join(sorted(sens & {'bank_details', 'identity_documents'})).replace('_', ' ')} — could enable financial or identity fraud.")
    elif "payment" in sens or "make_payment" in lingua["calls_to_action"]:
        pts += 2; drivers.append("Requests a payment.")
    if not cred and category == "credential_phishing":
        pts += 2; drivers.append("Directs the recipient to a verification page where credentials would likely be requested.")
    if any(u["lookalikes"] for u in urls):
        pts += 1; drivers.append("Uses a domain that imitates an official domain, which makes the deception more convincing.")
    if lingua["identity_type"] in ("financial_institution", "government", "university_office"):
        pts += 1; drivers.append(f"Claims authority as a {lingua['identity_type'].replace('_', ' ')}, which increases trust.")
    if lingua["urgency"]["level"] == "high":
        pts += 1; drivers.append("High time pressure reduces the chance recipients verify it.")
    if related >= 3:
        pts += 1; drivers.append(f"{related} related incidents suggest wider exposure.")
    if category == "likely_legitimate_notice":
        pts -= 5; drivers.append("Appears to be a legitimate notice (official domain, safety guidance).")
    if not urls and not lingua["calls_to_action"]:
        pts -= 1; drivers.append("No link or requested action.")
    level = "critical" if pts >= 8 else "high" if pts >= 5 else "medium" if pts >= 3 else "low" if pts >= 1 else "informational"
    return {"level": level, "drivers": drivers or ["No serious-harm characteristics identified."], "points": pts,
            "note": "Severity describes potential seriousness if the threat is real. It is not a measure of confidence."}


def assess_completeness(checks: list[dict[str, Any]]) -> dict[str, Any]:
    applicable = [c for c in checks if c["applicable"]]
    done = sum(1.0 if c["status"] == "done" else 0.5 if c["status"] == "partial" else 0 for c in applicable)
    score = done / len(applicable) if applicable else 0.0
    from .common import completeness_level
    return {"score": round(score, 3), "level": completeness_level(score), "checks": checks}
