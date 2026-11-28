"""Human Impact Simulator — assumption-driven *potential* impact scenarios.

Nothing here claims an impact has occurred. Every scenario lists its assumptions explicitly, inherits
(and is discounted from) the evidence confidence, and labels user-entered numbers as assumptions.
"""
from __future__ import annotations

from typing import Any

from .common import confidence_level

LEVELS = ["none", "low", "moderate", "high"]
AUDIENCES = {
    "students": {"label": "Students", "financial": 1, "privacy": 2, "reputation": 1, "operational": 1, "community": 2},
    "customers": {"label": "Customers", "financial": 2, "privacy": 2, "reputation": 2, "operational": 1, "community": 1},
    "employees": {"label": "Employees", "financial": 1, "privacy": 2, "reputation": 1, "operational": 3, "community": 1},
    "organizations": {"label": "Organisations", "financial": 2, "privacy": 1, "reputation": 3, "operational": 2, "community": 1},
    "general_public": {"label": "General public", "financial": 2, "privacy": 2, "reputation": 1, "operational": 0, "community": 2},
}
SCENARIOS = {
    "credential_capture": {"title": "Credential capture", "applies": lambda c, s: c in ("credential_phishing", "impersonation") or "password" in s,
                           "consequences": ["Accounts accessed by an unauthorised party", "Further phishing sent from compromised accounts", "Exposure of personal records held in the account"],
                           "dims": {"financial": 1, "privacy": 3, "reputation": 2, "operational": 2, "community": 2}},
    "financial_loss": {"title": "Direct financial loss", "applies": lambda c, s: c in ("delivery_fee_scam", "advance_fee_or_financial_fraud", "payment_fraud") or "payment" in s or "bank_details" in s,
                       "consequences": ["Small payments or card details captured", "Bank details reused for larger fraud"],
                       "dims": {"financial": 3, "privacy": 2, "reputation": 1, "operational": 1, "community": 1}},
    "voice_social_engineering": {"title": "Phone-based social engineering", "applies": lambda c, s: c == "callback_scam",
                                 "consequences": ["Recipients disclose identity details or OTPs over the phone"],
                                 "dims": {"financial": 2, "privacy": 3, "reputation": 1, "operational": 1, "community": 1}},
    "brand_trust": {"title": "Erosion of trust in the impersonated organisation", "applies": lambda c, s: c != "likely_legitimate_notice",
                    "consequences": ["Recipients ignore genuine notices", "Increased load on helpdesks and official channels"],
                    "dims": {"financial": 0, "privacy": 0, "reputation": 2, "operational": 2, "community": 2}},
}


def simulate(category: str, sensitive: list[str], severity: str, confidence_score: float, related_reports: int, evidence_refs: list[dict[str, Any]],
             assumptions: dict[str, Any]) -> dict[str, Any]:
    audience = assumptions.get("audience", "students")
    aud = AUDIENCES.get(audience, AUDIENCES["general_public"])
    size = max(0, int(assumptions.get("audience_size") or 0))
    rate_lo = float(assumptions.get("interaction_rate_low", 1.0)) / 100
    rate_hi = float(assumptions.get("interaction_rate_high", 3.0)) / 100
    confirmed = bool(assumptions.get("confirmed_harm", False))
    base_assumptions = [
        {"text": f"Audience: {aud['label']}", "source": "analyst assumption"},
        {"text": f"Estimated recipients: {size:,}" if size else "Number of recipients unknown", "source": "analyst assumption" if size else "unknown"},
        {"text": f"Interaction rate between {rate_lo:.0%} and {rate_hi:.0%}", "source": "analyst assumption (not measured)"},
        {"text": f"{related_reports} related report(s) currently linked", "source": "OMNIS relationship data"},
    ]
    scenarios = []
    for key, sc in SCENARIOS.items():
        if not sc["applies"](category, sensitive):
            continue
        dims = {}
        for d, base in sc["dims"].items():
            v = round((base * 0.6 + aud[d] * 0.4))
            if severity in ("critical", "high"):
                v += 0
            elif severity in ("low", "informational"):
                v -= 1
            v = max(0, min(3, v))
            dims[d] = {"level": LEVELS[v], "value": v, "why": f"Scenario baseline {LEVELS[base]}, adjusted for {aud['label'].lower()} ({LEVELS[aud[d]]} sensitivity)" + ("; reduced for low assessed severity" if severity in ("low", "informational") else "")}
        n_assump = len([a for a in base_assumptions if a["source"].startswith("analyst")])
        conf = max(0.0, confidence_score - 0.07 * n_assump - (0.1 if not size else 0))
        exposure = None
        if size:
            exposure = {"low": int(size * rate_lo), "high": int(size * rate_hi),
                        "statement": f"If {rate_lo:.0%}–{rate_hi:.0%} of an estimated {size:,} recipients interacted, roughly {int(size * rate_lo):,}–{int(size * rate_hi):,} people could be exposed. This is an assumption-based range, not a measurement."}
        scenarios.append({"key": key, "title": sc["title"], "consequences": sc["consequences"], "dimensions": dims, "exposure": exposure,
                          "confidence": round(conf, 2), "confidence_level": confidence_level(conf),
                          "status": "confirmed by evidence" if confirmed else "hypothetical — no evidence that this impact has occurred",
                          "supporting_evidence": evidence_refs[:6]})
    return {"audience": aud["label"], "assumptions": base_assumptions, "scenarios": scenarios,
            "disclaimer": "Potential impact scenarios. They describe what could happen under stated assumptions; they do not report harm that has occurred."}
