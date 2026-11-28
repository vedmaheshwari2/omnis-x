"""Incident DNA — the normalised, extensible fingerprint of an incident.

Every attribute carries a confidence and a basis. Attributes that could not be determined are listed
as *unknown* rather than guessed. Similar DNA never, by itself, proves common origin.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .. import config

SOURCE_CHANNELS = {
    "sms": "mobile messaging", "email": "email", "url": "web link", "screenshot": "screen capture",
    "image": "image", "qr": "printed / physical QR", "pdf": "document", "manual": "analyst description",
    "community": "community report", "social": "social media", "phone_call": "voice call",
}

DIMENSIONS = ["language", "communication", "structure", "urgency", "claimed_identity", "brand_references", "visual",
              "url", "indicators", "temporal", "source", "context"]


def detect_category(lingua: dict[str, Any], urls: list[dict[str, Any]], has_official_match: bool) -> tuple[str, list[str]]:
    sens = set(lingua["sensitive_requests"])
    cta = set(lingua["calls_to_action"])
    ctype = lingua["communication_type"]
    why: list[str] = []
    lookalike = any(u["lookalikes"] for u in urls)
    if has_official_match and lingua["reassurance"] and not sens & {"password", "otp", "bank_details"}:
        why.append("links only to the manually supplied official domain and contains safety guidance")
        return "likely_legitimate_notice", why
    if sens & {"password", "otp"} or "enter_credentials" in cta or (ctype == "account_security" and cta & {"click_link", "scan_qr", "verify_account"} and urls):
        why.append("asks for credentials or account verification through a link")
        return "credential_phishing", why
    if (ctype == "delivery_notice" or "delivery_notice" in lingua["secondary_types"] or lingua["identity_type"] == "delivery_service") and (sens & {"payment"} or "make_payment" in cta):
        why.append("delivery notice that requests a payment")
        return "delivery_fee_scam", why
    if sens & {"bank_details"} or (ctype == "prize_or_offer" and ("submit_details" in cta or "make_payment" in cta)):
        why.append("requests financial details in exchange for a benefit")
        return "advance_fee_or_financial_fraud", why
    if "call_number" in cta and not urls:
        why.append("pressures the recipient to call a number")
        return "callback_scam", why
    if lookalike:
        why.append("uses a domain resembling an official domain")
        return "impersonation", why
    if ctype == "payment_request" and "make_payment" in cta:
        return "payment_fraud", ["requests payment"]
    if urls and lingua["urgency"]["level"] in ("medium", "high"):
        return "suspicious_link", ["urgent message containing a link"]
    return "unclassified", ["no decisive pattern"]


def build(incident: dict[str, Any], lingua: dict[str, Any], urls: list[dict[str, Any]], evidence_meta: list[dict[str, Any]],
          indicators: list[dict[str, Any]], detected_category: str) -> dict[str, Any]:
    unknowns: list[dict[str, str]] = []
    conf: dict[str, dict[str, Any]] = {}

    lang = lingua["language"]
    conf["language"] = {"score": lang["confidence"], "basis": lang["method"]}
    if lang["language"] == "unknown":
        unknowns.append({"attribute": "language", "reason": "Not enough text to determine the language."})

    text_len = lingua["structure"]["characters"]
    text_basis = 0.85 if text_len > 120 else 0.6 if text_len > 40 else 0.3
    conf["communication"] = {"score": text_basis if lingua["communication_type"] != "general_message" else 0.3,
                             "basis": f"keyword evidence: {', '.join(lingua['communication_evidence'][:3]) or 'none'}"}
    conf["structure"] = {"score": 0.95 if text_len else 0.0, "basis": "measured directly from text"}
    conf["urgency"] = {"score": 0.9 if lingua["urgency"]["triggers"] else 0.6, "basis": "lexicon matches" if lingua["urgency"]["triggers"] else "absence of urgency terms (weaker evidence)"}

    brands = [b["name"] for b in lingua["brands"]]
    signature = lingua["structure"]["signature"]
    conf["claimed_identity"] = {"score": 0.8 if lingua["identity_type"] != "unspecified" else 0.25,
                                "basis": f"identity cues: {', '.join(lingua['identity_evidence'][:3]) or 'none found'}"}
    if lingua["identity_type"] == "unspecified" and not brands:
        unknowns.append({"attribute": "claimed_identity", "reason": "The message does not clearly claim an identity."})
    conf["brand_references"] = {"score": max([b["confidence"] for b in lingua["brands"]], default=0.0),
                                "basis": ", ".join(f"{b['name']} ({b['source']})" for b in lingua["brands"]) or "no brand reference found"}

    images = [m for m in evidence_meta if m.get("kind") in ("image", "screenshot", "qr")]
    if images:
        m = images[0]
        visual = {"available": True, "layout": m.get("layout"), "ui_theme": m.get("ui_theme"), "palette": m.get("palette", [])[:5],
                  "perceptual_hash": m.get("perceptual_hash"), "qr_present": any(i.get("qr_payloads") for i in images),
                  "ocr_used": any(i.get("ocr", {}).get("available") for i in images)}
        conf["visual"] = {"score": 0.85, "basis": "measured from image pixels"}
    else:
        visual = {"available": False}
        conf["visual"] = {"score": 0.0, "basis": "no visual evidence"}
        unknowns.append({"attribute": "visual", "reason": "No screenshot or image was supplied, so visual characteristics are unknown."})

    url_dna = {
        "count": len(urls),
        "registered_domains": sorted({u["registered_domain"] for u in urls}),
        "tlds": sorted({u["tld"] for u in urls if u["tld"]}),
        "lookalike_of": sorted({lk["official_domain"] for u in urls for lk in u["lookalikes"]}),
        "official_domains_used": sorted({u["official_match"]["domain"] for u in urls if u["official_match"]}),
        "shortener": any(u["is_shortener"] for u in urls),
        "lure_keywords": sorted({k for u in urls for o in u["observations"] if o["code"] == "lure_keywords" for k in o["text"].split(": ", 1)[-1].rstrip(".").split(", ")}),
        "max_structural_risk": max([u["structural_risk"] for u in urls], default=0.0),
    }
    conf["url"] = {"score": 0.95 if urls else 0.7, "basis": "parsed from URL strings (offline)" if urls else "no URL present in the evidence"}

    observed_at = incident.get("observed_at")
    submitted_at = incident.get("submitted_at")
    delay = None
    if isinstance(observed_at, datetime) and isinstance(submitted_at, datetime):
        delay = round((submitted_at - observed_at).total_seconds() / 3600, 1)
    temporal = {
        "observed_at": observed_at.isoformat() if isinstance(observed_at, datetime) else None,
        "submitted_at": submitted_at.isoformat() if isinstance(submitted_at, datetime) else None,
        "hour_of_day": observed_at.hour if isinstance(observed_at, datetime) else None,
        "weekday": observed_at.strftime("%A") if isinstance(observed_at, datetime) else None,
        "deadline": lingua["structure"]["deadline"],
        "reporting_delay_hours": delay,
        "dates_mentioned": lingua["date_mentions"],
    }
    if not isinstance(observed_at, datetime):
        unknowns.append({"attribute": "temporal.observed_at", "reason": "The time the message was received was not provided."})
    conf["temporal"] = {"score": 0.9 if observed_at else 0.4, "basis": "reporter-supplied time" if observed_at else "submission time only"}

    source = incident.get("source_type", "manual")
    conf["source"] = {"score": 0.9, "basis": "declared by reporter"}
    conf["indicators"] = {"score": 0.95 if indicators else 0.7, "basis": "rule-based extraction" if indicators else "no indicators extracted"}
    conf["context"] = {"score": 0.6, "basis": "derived from rules over the other attributes"}

    emails = [m for m in evidence_meta if m.get("kind") == "email"]
    if source == "email" and not any(m.get("headers_complete") for m in emails):
        unknowns.append({"attribute": "sender_infrastructure", "reason": "Full email headers (Received chain, SPF/DKIM/DMARC results) were not supplied."})
    if urls:
        unknowns.append({"attribute": "url_reputation", "reason": "No external reputation data is configured; OMNIS does not visit URLs."})
        unknowns.append({"attribute": "domain_registration", "reason": "Domain registration date and registrant are unknown (no authorised lookup performed)."})

    fingerprint = {
        "language": {"primary": lang["language"], "code": lang["code"], "script": lang["script"]},
        "communication": {"type": lingua["communication_type"], "secondary": lingua["secondary_types"], "tone": lingua["tone"],
                          "formality": lingua["formality"], "greeting": lingua["structure"]["greeting"]},
        "structure": {k: lingua["structure"][k] for k in ("length_bucket", "sentences", "uppercase_ratio", "exclamations", "has_money_amount")},
        "urgency": {"level": lingua["urgency"]["level"], "triggers": lingua["urgency"]["triggers"][:6]},
        "claimed_identity": {"type": lingua["identity_type"], "name": brands[0] if brands else None, "signature": signature},
        "brand_references": brands,
        "requested_actions": lingua["calls_to_action"],
        "sensitive_requests": lingua["sensitive_requests"],
        "visual": visual,
        "url": url_dna,
        "indicators": [{"type": i["type"], "value": i["value"]} for i in indicators][:30],
        "temporal": temporal,
        "source": {"type": source, "channel": SOURCE_CHANNELS.get(source, source)},
        "context": {"reported_category": incident.get("category") or "unknown", "detected_category": detected_category,
                    "themes": lingua["key_terms"][:8]},
    }
    return {
        "schema_version": config.DNA_SCHEMA_VERSION,
        "fingerprint": fingerprint,
        "attribute_confidence": conf,
        "unknowns": unknowns,
        "semantic_terms": lingua["key_terms"],
    }
