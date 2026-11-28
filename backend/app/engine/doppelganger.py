"""Digital Doppelgänger Detector — compares content that claims an identity with manually supplied
reference identity information. It reports inconsistencies; it does not declare content fraudulent
because of style differences, and never contacts the suspicious site."""
from __future__ import annotations

import re
from typing import Any

from .common import clamp, confidence_level, finding, ref
from .sentinel import levenshtein, registered_domain
from .spectra import hamming


def _hex(c: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", c.strip())
    if not m:
        return None
    v = m.group(1)
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def _palette_distance(a: list[str], b: list[str]) -> float | None:
    pa = [x for x in (_hex(c) for c in a) if x]
    pb = [x for x in (_hex(c) for c in b) if x]
    if not pa or not pb:
        return None
    total = 0.0
    for c in pb:
        total += min(((c[0] - d[0]) ** 2 + (c[1] - d[1]) ** 2 + (c[2] - d[2]) ** 2) ** 0.5 for d in pa)
    return total / len(pb) / 441.7


def compare(incident: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    fp = incident["fingerprint"]
    name = reference["name"]
    names = [name.lower(), *[a.lower() for a in reference.get("aliases", [])]]
    claimed = [b for b in fp["brand_references"]]
    resemblance: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    matches: list[dict[str, Any]] = []
    unknowns: list[str] = []

    if any(c.lower() in names for c in claimed):
        resemblance.append(finding("observed", f"Explicitly references {name}.", [ref("dna", incident["id"])]))
    else:
        best = min((levenshtein(c.lower(), n) for c in claimed for n in names), default=99)
        if best <= 3:
            resemblance.append(finding("derived", f"Name closely resembles {name} (edit distance {best}).", []))
    official = [d.lower() for d in reference.get("official_domains", [])]
    official_regs = {registered_domain(d)[0] for d in official}
    doms = fp["url"]["registered_domains"]
    if not doms:
        unknowns.append("No domains in the evidence to compare with official domains.")
    for d in doms:
        if d in official_regs:
            matches.append(finding("observed", f"Domain {d} is one of the official domains supplied for {name}.", []))
        else:
            lbl = d.split(".")[0]
            sim = [o for o in official_regs if o.split(".")[0] in re.split(r"[-.]", lbl) or levenshtein(lbl, o.split(".")[0]) <= 2]
            if sim:
                resemblance.append(finding("derived", f"Domain {d} resembles the official {sim[0]}.", []))
                mismatches.append(finding("observed", f"Domain {d} does not correspond to the supplied official domain(s) ({', '.join(sorted(official_regs))}).", []))
            else:
                mismatches.append(finding("observed", f"Domain {d} is unrelated to the supplied official domain(s).", []))
    emails = [i["normalized"] for i in incident["indicators"] if i["type"] == "email"]
    hashed = [i for i in incident["indicators"] if i["type"] == "email_hash"]
    off_emails = [e.lower() for e in reference.get("official_emails", [])]
    for e in emails:
        dom = e.split("@")[-1]
        if e in off_emails or any(dom == o or dom.endswith("." + o) for o in official_regs):
            matches.append(finding("observed", f"Contact address {e} matches the official domain.", []))
        else:
            mismatches.append(finding("observed", f"Contact address {e} does not match {name}'s official addresses or domains.", []))
    for h in hashed:
        mismatches.append(finding("observed", f"Uses a free-mail contact address ({h['details'].get('domain', 'free-mail')}), not an official {name} address.", []))
    for pol in reference.get("communication_policies", []):
        low = pol.lower()
        if ("password" in low and "password" in fp["sensitive_requests"]) or ("otp" in low and "otp" in fp["sensitive_requests"]):
            mismatches.append(finding("derived", f"Requests information that {name}'s stated policy says it never requests (“{pol}”).", []))
    visual = fp["visual"]
    vis_note = None
    if visual.get("available") and reference.get("brand_colors"):
        dist = _palette_distance(reference["brand_colors"], visual.get("palette", []))
        if dist is not None:
            vis_note = round(dist, 2)
            if dist < 0.18:
                resemblance.append(finding("derived", f"Colour palette is close to {name}'s reference colours (distance {dist:.2f}).", []))
            else:
                mismatches.append(finding("derived", f"Colour palette differs from the reference colours (distance {dist:.2f}). Style differences alone do not indicate fraud.", [], weak=True))
    elif not visual.get("available"):
        unknowns.append("No image evidence, so visual comparison is not possible.")
    else:
        unknowns.append("No reference colours supplied.")
    if visual.get("available") and reference.get("reference_image_hash"):
        hd = hamming(visual.get("perceptual_hash", ""), reference["reference_image_hash"])
        (resemblance if hd <= 12 else mismatches).append(finding("derived", f"Perceptual-hash distance to the reference image: {hd}/64.", [], weak=hd > 12))
    if not reference.get("official_emails"):
        unknowns.append("No official sender addresses supplied.")
    unknowns.append("Whether the organisation uses third-party services (mailing platforms, survey tools) not listed in the reference.")

    strong_mismatch = [m for m in mismatches if not m.get("weak")]
    identity_similarity = clamp(0.35 * len(resemblance) + 0.15 * len(matches))
    inconsistency = clamp(0.25 * len(strong_mismatch) - 0.25 * len(matches))
    conf = clamp(0.25 + 0.12 * (len(strong_mismatch) + len(matches)) - 0.05 * len(unknowns), 0.05, 0.8)
    alts = [{"explanation": f"{name} uses a third-party service domain not included in the reference data", "plausibility": "moderate" if strong_mismatch else "low"},
            {"explanation": "The reference data is incomplete or outdated", "plausibility": "low" if len(official) >= 2 else "moderate"},
            {"explanation": "A legitimate partner or vendor acting on the organisation's behalf", "plausibility": "low"}]
    if identity_similarity < 0.3:
        verdict = "The content does not strongly resemble this identity; comparison is of limited relevance."
    elif strong_mismatch and not matches:
        verdict = f"The content imitates {name} but its technical identifiers do not match the supplied reference. Consistent with impersonation; verify with {name}."
    elif matches and not strong_mismatch:
        verdict = f"The content's identifiers match the supplied reference for {name}. This supports, but does not prove, legitimacy."
    else:
        verdict = "Mixed: some identifiers match the reference and others do not."
    return {"reference": {"id": reference["id"], "name": name}, "incident_id": incident["id"], "identity_similarity": round(identity_similarity, 2),
            "inconsistency": round(inconsistency, 2), "resemblance": resemblance, "matches": matches, "mismatches": mismatches, "unknowns": unknowns,
            "alternative_explanations": alts, "palette_distance": vis_note, "confidence": round(conf, 2), "confidence_level": confidence_level(conf), "assessment": verdict}
