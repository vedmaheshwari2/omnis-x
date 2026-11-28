"""Missing Evidence Engine — ranks evidence gaps by *usefulness*: how much uncertainty a piece of evidence
could resolve across the open hypotheses it bears on. Gaps are only derived from conditions present in
the data (an unknown attribute, an unverified claim); they are never invented."""
from __future__ import annotations

from typing import Any


def uncertainty(score: float) -> float:
    """1.0 when a hypothesis sits at 0.5 (most undecided), approaching 0.2 at the extremes."""
    return max(0.2, 1 - abs(score - 0.5) * 1.6)


def prioritise(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for c in candidates:
        k = c["key"]
        m = merged.setdefault(k, {**c, "resolves": [], "hyp_scores": [], "incident_ids": set()})
        if c.get("hypothesis_id"):
            m["resolves"].append(c["hypothesis_id"])
            m["hyp_scores"].append(c.get("hypothesis_score", 0.5))
        m["incident_ids"].update(c.get("incident_ids", []))
        m["power"] = max(m["power"], c["power"])
    out = []
    for m in merged.values():
        unc = sum(uncertainty(s) for s in m["hyp_scores"]) or 0.3
        usefulness = m["power"] * min(1.5, unc) / 1.5
        if m.get("impact_only"):
            usefulness = min(usefulness, 0.45)
        prio = "high" if usefulness >= 0.55 else "medium" if usefulness >= 0.28 else "low"
        n = len(set(m["resolves"]))
        reason = (f"Bears on {n} open hypothes{'is' if n == 1 else 'es'}; discriminating power {m['power']:.1f}; "
                  f"current uncertainty {'high' if unc >= 1 else 'moderate' if unc >= 0.6 else 'low'}.")
        if m.get("impact_only"):
            reason += " Affects the impact assessment rather than whether the incident is malicious."
        out.append({"subject_key": m["key"], "title": m["title"], "why_it_matters": m["why"], "next_safe_step": m["next_step"],
                    "resolves": sorted(set(m["resolves"])), "priority": prio, "priority_score": round(usefulness, 3),
                    "priority_reason": reason, "incident_ids": sorted(m["incident_ids"])})
    out.sort(key=lambda g: g["priority_score"], reverse=True)
    return out
