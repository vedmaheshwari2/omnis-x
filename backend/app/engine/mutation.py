"""Evidence DNA Mutation Tracker — how characteristics change across variants of a possible campaign.
Variants are compared in observation order. Shared/changed/new/removed attributes are listed; low-confidence
attributes are reported as uncertain. Variants are never labelled the same campaign by this module."""
from __future__ import annotations

from typing import Any

TRACKED = [
    ("Language", lambda f: f["language"]["primary"]),
    ("Communication type", lambda f: f["communication"]["type"]),
    ("Urgency", lambda f: f["urgency"]["level"]),
    ("Claimed identity", lambda f: f["claimed_identity"]["type"]),
    ("Brand", lambda f: ", ".join(f["brand_references"]) or None),
    ("Requested actions", lambda f: ", ".join(f["requested_actions"]) or None),
    ("Sensitive requests", lambda f: ", ".join(f["sensitive_requests"]) or None),
    ("Domains", lambda f: ", ".join(f["url"]["registered_domains"]) or None),
    ("Look-alike target", lambda f: ", ".join(f["url"]["lookalike_of"]) or None),
    ("Channel", lambda f: f["source"]["type"]),
    ("Visual layout", lambda f: f["visual"].get("layout") if f["visual"].get("available") else None),
    ("Greeting", lambda f: f["communication"]["greeting"]),
]
CONF_KEY = {"Language": "language", "Communication type": "communication", "Urgency": "urgency", "Claimed identity": "claimed_identity",
            "Brand": "brand_references", "Domains": "url", "Look-alike target": "url", "Visual layout": "visual"}


def track(variants: list[dict[str, Any]], relationships: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    variants = sorted(variants, key=lambda v: v["observed_at"] or v["submitted_at"] or "")
    rows = []
    for name, fn in TRACKED:
        vals = []
        for v in variants:
            try:
                val = fn(v["fingerprint"])
            except Exception:
                val = None
            c = v["attribute_confidence"].get(CONF_KEY.get(name, ""), {}).get("score", 0.8)
            vals.append({"incident_id": v["id"], "value": val, "confidence": c})
        known = [x["value"] for x in vals if x["value"] is not None]
        status = "unknown" if not known else "shared" if len(set(known)) == 1 and len(known) == len(vals) else "changed"
        uncertain = [x["incident_id"] for x in vals if x["value"] is not None and x["confidence"] < 0.5]
        rows.append({"attribute": name, "values": vals, "status": status, "uncertain_in": uncertain})
    steps = []
    for prev, cur in zip(variants, variants[1:]):
        changes = {"shared": [], "changed": [], "new": [], "removed": [], "uncertain": []}
        for name, fn in TRACKED:
            try:
                a, b = fn(prev["fingerprint"]), fn(cur["fingerprint"])
            except Exception:
                a = b = None
            ca = prev["attribute_confidence"].get(CONF_KEY.get(name, ""), {}).get("score", 0.8)
            cb = cur["attribute_confidence"].get(CONF_KEY.get(name, ""), {}).get("score", 0.8)
            if a is None and b is None:
                continue
            if min(ca, cb) < 0.5:
                changes["uncertain"].append({"attribute": name, "from": a, "to": b})
            elif a == b:
                changes["shared"].append({"attribute": name, "value": a})
            elif a is None:
                changes["new"].append({"attribute": name, "value": b})
            elif b is None:
                changes["removed"].append({"attribute": name, "value": a})
            else:
                changes["changed"].append({"attribute": name, "from": a, "to": b})
        key = tuple(sorted([prev["id"], cur["id"]]))
        rel = relationships.get(key)
        steps.append({"from": prev["id"], "to": cur["id"], **changes,
                      "relationship": {"id": rel["id"], "confidence_level": rel["confidence_level"], "verification_status": rel["verification_status"], "nature": rel["nature"]} if rel else None,
                      "note": None if rel else "No relationship has been established between these two variants; they are compared only because they were selected."})
    return {"variants": [{"id": v["id"], "title": v["title"], "observed_at": v["observed_at"]} for v in variants], "matrix": rows, "steps": steps,
            "caution": "Shared characteristics do not establish that variants belong to the same campaign."}
