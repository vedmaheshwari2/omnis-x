"""Rule-based indicator extraction (deterministic). Indicators are display-safe (URLs defanged,
personal identifiers hashed) and carry a normalised comparison key."""
from __future__ import annotations

import re
from typing import Any

from . import sentinel
from .privacy import EMAIL_RE, FREEMAIL

REF_CODE_RE = re.compile(r"(?i)\b(?:ref(?:erence)?|case|ticket|txn|application)\s*(?:no\.?|id|#|:)?\s*[:#]?\s*([A-Z]{2,6}-\d{3,8})\b")
UPI_RE = re.compile(r"\b([\w.-]{2,})@(upi|ybl|okaxis|oksbi|okhdfcbank|paytm|ibl|axl|apl)\b", re.I)
WALLET_RE = re.compile(r"\b(bc1[a-z0-9]{25,39}|0x[a-fA-F0-9]{40})\b")


def extract(text: str, preserved: list[dict[str, Any]], references: list[dict[str, Any]], brand_tokens: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (indicators, url_analyses)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(t: str, value: str, norm: str, details: dict[str, Any] | None = None, evidence_id: str | None = None) -> None:
        k = f"{t}:{norm}"
        if k in seen:
            return
        seen.add(k)
        out.append({"type": t, "value": value, "normalized": norm, "details": details or {}, "evidence_id": evidence_id})

    urls = []
    for u in sentinel.extract_urls(text):
        a = sentinel.analyze_url(u, references, brand_tokens)
        urls.append(a)
        norm = (a["host"] + a["path"].rstrip("/")).lower()
        add("url", a["defanged"], norm, {"registered_domain": a["registered_domain"], "structural_risk": a["structural_risk"]})
        if a["is_ip"]:
            add("ip", a["host"], a["host"])
        else:
            add("domain", a["registered_domain"].replace(".", "[.]"), a["registered_domain"], {"tld": a["tld"], "official_match": bool(a["official_match"]),
                                                                                                   "lookalike_of": [l["official_domain"] for l in a["lookalikes"]]})
    for m in EMAIL_RE.finditer(text):
        e = m.group().lower()
        dom = e.split("@")[1]
        if dom in FREEMAIL:
            continue
        add("email", e.replace(".", "[.]"), e, {"domain": dom})
        if not any(u["registered_domain"] == sentinel.registered_domain(dom)[0] for u in urls):
            reg = sentinel.registered_domain(dom)[0]
            a = sentinel.analyze_url("http://" + dom, references, brand_tokens)
            add("domain", reg.replace(".", "[.]"), reg, {"from_email": True, "official_match": bool(a["official_match"]),
                                                          "lookalike_of": [l["official_domain"] for l in a["lookalikes"]]})
    for m in REF_CODE_RE.finditer(text):
        add("reference_code", m.group(1).upper(), m.group(1).upper())
    for m in UPI_RE.finditer(text):
        add("wallet", m.group(0).lower(), m.group(0).lower(), {"kind": "UPI handle"})
    for m in WALLET_RE.finditer(text):
        add("wallet", m.group(1), m.group(1).lower(), {"kind": "crypto address"})
    for p in preserved:
        add(p["type"], p["value"], p["normalized"], p.get("details"))
    return out, urls
