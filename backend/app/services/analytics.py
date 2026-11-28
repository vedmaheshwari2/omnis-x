"""Analytics computed from stored records only (no fabricated series)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M
from ..clock import now
from ..engine.common import CONFIDENCE_LEVELS, SEVERITY_LEVELS


def compute(db: Session, days: int | None = None, investigation_id: str | None = None, allowed: set[str] | None = None) -> dict[str, Any]:
    incs = [i for i in db.scalars(select(M.Incident)) if allowed is None or i.id in allowed]
    if investigation_id:
        incs = [i for i in incs if i.investigation_id == investigation_id]
    anchor = max((i.submitted_at for i in incs), default=now())
    if days:
        start = anchor - timedelta(days=days)
        incs = [i for i in incs if i.submitted_at >= start]
    ids = {i.id for i in incs}
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ids and r.target_id in ids]
    cons = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids]
    evs = [e for e in db.scalars(select(M.TimelineEvent)) if (e.incident_id in ids) or (investigation_id and e.investigation_id == investigation_id) or (not investigation_id and e.incident_id is None)]
    community = list(db.scalars(select(M.CommunityReport))) if allowed is not None else []
    by_day = Counter(i.submitted_at.date().isoformat() for i in incs)
    obs_day = Counter(i.observed_at.date().isoformat() for i in incs if i.observed_at)
    days_sorted = sorted(set(by_day) | set(obs_day))
    hours = Counter(i.observed_at.hour for i in incs if i.observed_at)
    weekdays = Counter(i.observed_at.strftime("%a") for i in incs if i.observed_at)
    ind_counter: Counter = Counter()
    ind_types: Counter = Counter()
    ind_label = {}
    for i in incs:
        for ind in {f"{x.type}:{x.normalized}": x for x in i.indicators}.values():
            k = f"{ind.type}:{ind.normalized}"
            ind_counter[k] += 1
            ind_types[ind.type] += 1
            ind_label[k] = {"type": ind.type, "value": ind.value}
    brands: Counter = Counter()
    for i in incs:
        for b in (i.dna.fingerprint["brand_references"] if i.dna else []):
            brands[b] += 1
    conf_points = []
    for i in incs:
        for h in i.confidence_history or []:
            conf_points.append({"at": h["at"], "incident_id": i.id, "score": h["score"], "level": h["level"], "reason": h["reason"]})
    conf_points.sort(key=lambda x: x["at"])
    activity = defaultdict(Counter)
    for e in evs:
        activity[e.at.date().isoformat()][e.actor] += 1
    con_day = Counter(c.created_at.date().isoformat() for c in cons)
    synthetic = any(i.is_synthetic for i in incs)
    return {
        "scope": {"incidents": len(incs), "days": days, "investigation_id": investigation_id, "contains_demo_data": synthetic,
                  "range": [min((i.submitted_at for i in incs), default=anchor).isoformat(), anchor.isoformat()]},
        "incident_trend": [{"day": d, "submitted": by_day.get(d, 0), "observed": obs_day.get(d, 0)} for d in days_sorted],
        "category_distribution": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(i.detected_category for i in incs).most_common()],
        "reported_category_distribution": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(i.category for i in incs).most_common()],
        "severity_distribution": [{"name": s, "value": sum(1 for i in incs if i.severity == s)} for s in SEVERITY_LEVELS],
        "confidence_distribution": [{"name": c.replace("_", " "), "value": sum(1 for i in incs if i.confidence_level == c)} for c in CONFIDENCE_LEVELS],
        "hour_of_day": [{"hour": h, "count": hours.get(h, 0)} for h in range(24)],
        "weekday": [{"day": d, "count": weekdays.get(d, 0)} for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]],
        "language_distribution": [{"name": k, "value": v} for k, v in Counter(i.dna.fingerprint["language"]["primary"] for i in incs if i.dna).most_common()],
        "source_distribution": [{"name": k, "value": v} for k, v in Counter(i.source_type for i in incs).most_common()],
        "brand_impersonation": [{"name": k, "value": v} for k, v in brands.most_common(10)],
        "indicator_types": [{"name": k.replace("_", " "), "value": v} for k, v in ind_types.most_common()],
        "recurring_indicators": [{**ind_label[k], "incidents": n} for k, n in ind_counter.most_common(12) if n >= 2],
        "relationship_patterns": {
            "by_nature": [{"name": k, "value": v} for k, v in Counter(r.nature for r in rels).most_common()],
            "by_type": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(r.rel_type for r in rels).most_common()],
            "by_status": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(r.verification_status for r in rels).most_common()],
            "by_confidence": [{"name": c.replace("_", " "), "value": sum(1 for r in rels if r.confidence_level == c)} for c in CONFIDENCE_LEVELS],
        },
        "community_trend": [{"day": d, "reports": n} for d, n in sorted(Counter(r.created_at.date().isoformat() for r in community).items())],
        "investigation_activity": [{"day": d, **dict(c)} for d, c in sorted(activity.items())],
        "activity_actors": sorted({a for c in activity.values() for a in c}),
        "confidence_trend": conf_points,
        "contradiction_trend": [{"day": d, "count": n} for d, n in sorted(con_day.items())],
        "contradiction_types": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(c.ctype for c in cons).most_common()],
        "contradiction_status": [{"name": k.replace("_", " "), "value": v} for k, v in Counter(c.status for c in cons).most_common()],
    }
