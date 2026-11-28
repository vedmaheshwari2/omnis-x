"""Shared vocabulary for every specialist module.

OMNIS keeps three measurements strictly separate and never merges them into one number:
  * Threat severity        – how serious the threat could be
  * Evidence confidence    – how strongly evidence supports the current assessment
  * Investigation completeness – how much relevant available information has been examined

Confidence scores are *formula-based ordinal indicators*, not calibrated probabilities.
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable

from .. import config

SEVERITY_LEVELS = ["critical", "high", "medium", "low", "informational", "unassessed"]
CONFIDENCE_LEVELS = ["very_low", "low", "moderate", "high", "very_high"]
COMPLETENESS_LEVELS = ["early_stage", "partial", "substantial", "extensive"]

# Every statement OMNIS produces carries one of these epistemic kinds.
FINDING_KINDS = ["observed", "derived", "interpretation", "hypothesis", "unknown", "contradiction", "verification"]

CONFIDENCE_NOTE = (
    "Confidence is a formula-based ordinal assessment of evidence strength (quality, independence, "
    "relevance, consistency). It is not a calibrated probability."
)


def confidence_level(score: float) -> str:
    if score < 0.2:
        return "very_low"
    if score < 0.4:
        return "low"
    if score < 0.6:
        return "moderate"
    if score < 0.8:
        return "high"
    return "very_high"


def completeness_level(score: float) -> str:
    if score < 0.3:
        return "early_stage"
    if score < 0.55:
        return "partial"
    if score < 0.8:
        return "substantial"
    return "extensive"


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def finding(kind: str, text: str, refs: Iterable[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    assert kind in FINDING_KINDS, kind
    out: dict[str, Any] = {"kind": kind, "text": text, "refs": list(refs or [])}
    out.update(extra)
    return out


def ref(rtype: str, rid: str, label: str | None = None) -> dict[str, str]:
    return {"type": rtype, "id": str(rid), "label": label or str(rid)}


def private_hash(value: str) -> str:
    """Salted hash so personal identifiers (e.g. phone numbers) can be correlated without storing them."""
    return hashlib.sha256((config.PRIVACY_SALT + "|" + value).encode()).hexdigest()[:16]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
