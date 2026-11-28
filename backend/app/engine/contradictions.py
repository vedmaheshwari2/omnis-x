"""Contradiction discovery. Conflicting evidence is recorded side by side — never forced into one conclusion."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from .common import ref

OFFICE_RE = re.compile(r"(?i)\b(finance|examination|exam|admissions?|it|hostel|registrar'?s?|scholarship|accounts|security)\s+(office|cell|department|services|desk|team)\b")
CHANNEL_WORDS = {"email": ["email", "e-mail", "inbox", "mail"], "sms": ["sms", "text message", "texted"], "qr": ["poster", "qr"],
                 "url": ["website", "link"], "phone_call": ["called me", "phone call"]}
COMPATIBLE_CATEGORIES = {
    ("phishing", "credential_phishing"), ("credential_phishing", "credential_phishing"), ("impersonation", "credential_phishing"),
    ("impersonation", "impersonation"), ("delivery_scam", "delivery_fee_scam"), ("financial_fraud", "advance_fee_or_financial_fraud"),
    ("scholarship_scam", "advance_fee_or_financial_fraud"), ("callback_scam", "callback_scam"), ("legitimate", "likely_legitimate_notice"),
    ("phishing", "impersonation"), ("phishing", "suspicious_link"), ("phishing", "callback_scam"), ("delivery_scam", "payment_fraud"),
    ("scholarship_scam", "credential_phishing"), ("financial_fraud", "payment_fraud"),
}


def _c(key: str, ctype: str, ids: list[str], a_text: str, a_src: str, b_text: str, b_src: str, evidence: list[dict], significance: str) -> dict[str, Any]:
    return {"subject_key": key, "ctype": ctype, "incident_ids": ids, "claim_a": {"text": a_text, "source": a_src},
            "claim_b": {"text": b_text, "source": b_src}, "evidence": evidence, "significance": significance}


def incident_contradictions(inc: dict[str, Any], analysis: dict[str, Any], references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    iid = inc["id"]
    out: list[dict[str, Any]] = []
    obs: datetime | None = inc["observed_at"]
    sub: datetime | None = inc["submitted_at"]
    if obs and sub and obs > sub:
        out.append(_c(f"time-order:{iid}", "conflicting_timestamps", [iid], f"Observed at {obs:%d %b %Y %H:%M}", "reporter",
                      f"Submitted at {sub:%d %b %Y %H:%M}", "system", [ref("incident", iid)], "A message cannot be observed after it was reported; one of the times is wrong."))
    for m in analysis.get("metas", []):
        ev = [ref("evidence", m["evidence_id"])] if m.get("evidence_id") else []
        if m.get("kind") == "pdf" and m.get("created") and obs:
            created = datetime.fromisoformat(m["created"])
            if created > obs:
                out.append(_c(f"pdf-created:{iid}:{m['evidence_id']}", "conflicting_timestamps", [iid],
                              f"Reporter says the document was received {obs:%d %b %Y %H:%M}", "reporter",
                              f"PDF metadata says it was created {created:%d %b %Y %H:%M}", f"PDF metadata ({m['evidence_id']})", ev,
                              "The document appears to have been created after it was supposedly received. The reported time, the metadata, or the file version may be wrong — or the file was regenerated."))
        if m.get("kind") == "email" and m.get("date") and obs:
            hdr = datetime.fromisoformat(m["date"])
            if abs((hdr - obs).total_seconds()) > 48 * 3600:
                out.append(_c(f"email-date:{iid}", "conflicting_timestamps", [iid], f"Reporter says received {obs:%d %b %Y}", "reporter",
                              f"Email Date header says {hdr:%d %b %Y %H:%M}", f"email header ({m['evidence_id']})", ev,
                              "Header dates can be forged; a large gap is worth checking against the Received chain."))
        if m.get("kind") == "email" and m.get("from_address"):
            fdom = m["from_address"].split("@")[-1].lower()
            display = (m.get("from_display") or "").lower()
            for r in references:
                names = [r["name"].lower(), *[a.lower() for a in r.get("aliases", [])]]
                claims = any(n in display for n in names) or (inc.get("claimed_org", "").lower() in names)
                if claims and r.get("official_domains") and not any(fdom == d or fdom.endswith("." + d) for d in r["official_domains"]):
                    out.append(_c(f"sender-identity:{iid}:{r['id']}", "inconsistent_identity", [iid],
                                  f"Message presents itself as {r['name']} (display name “{m.get('from_display')}”)", "message content",
                                  f"Sender domain {fdom} is not among {r['name']}'s official domains ({', '.join(r['official_domains'])})", f"reference identity {r['id']}",
                                  ev + [ref("reference", r["id"], r["name"])], "The claimed identity and the technical sender do not match. Third-party mailing services can explain this, so it needs verification."))
            if m.get("reply_to"):
                rdom = m["reply_to"].split("@")[-1].lower()
                if rdom != fdom:
                    out.append(_c(f"reply-to:{iid}", "inconsistent_identity", [iid], f"From address uses {fdom}", "email header",
                                  f"Replies are redirected to {rdom}", "email header", ev, "Replies would go somewhere other than the apparent sender."))
    text = inc.get("text", "")
    offices, depts = [], []
    norm = {"exam": "examination", "admission": "admissions", "registrar's": "registrar", "registrars": "registrar"}
    for m in OFFICE_RE.finditer(text):
        dept = norm.get(m.group(1).lower(), m.group(1).lower())
        if dept not in depts:
            depts.append(dept)
            offices.append(f"{m.group(1).upper() if dept == 'it' else m.group(1).title()} {m.group(2).title()}")
    if len(offices) >= 2:
        out.append(_c(f"office:{iid}", "inconsistent_identity", [iid], f"Message is presented as coming from the {offices[0]}", "message content",
                      f"It is also attributed to the {offices[-1]}", "message content", [ref("incident", iid)],
                      "A genuine notice normally comes from one office. Mixed attributions can indicate a reused template — or a forwarded message."))
    det, rep = analysis.get("category", ""), (inc.get("category") or "unknown").lower()
    if rep not in ("unknown", "other", "") and det not in ("unclassified", "") and (rep, det) not in COMPATIBLE_CATEGORIES and rep != det:
        out.append(_c(f"category:{iid}", "conflicting_descriptions", [iid], f"Reporter categorised it as “{rep.replace('_', ' ')}”", "reporter",
                      f"Analysis indicates “{det.replace('_', ' ')}”", "OMNIS rule-based analysis", [ref("incident", iid)],
                      "The reporter may know context OMNIS lacks, or the analysis may be wrong. Review both."))
    desc = (inc.get("description") or "").lower()
    src = inc.get("source_type")
    for ch, words in CHANNEL_WORDS.items():
        if ch != src and src in CHANNEL_WORDS and any(re.search(r"\b" + re.escape(w) + r"\b", desc) for w in words) and not any(re.search(r"\b" + re.escape(w) + r"\b", desc) for w in CHANNEL_WORDS[src]):
            out.append(_c(f"channel:{iid}", "conflicting_descriptions", [iid], f"Source type recorded as {src}", "intake form",
                          f"Description mentions receiving it via {ch}", "reporter description", [ref("incident", iid)], "The delivery channel affects which evidence (e.g. email headers) can be requested."))
            break
    return out


def cross_contradictions(ctxs: list[dict[str, Any]], text_sim: dict[tuple[str, str], float]) -> list[dict[str, Any]]:
    out = []
    by_dom: dict[str, list[dict[str, Any]]] = {}
    for c in ctxs:
        for d in c["fingerprint"]["url"]["registered_domains"]:
            by_dom.setdefault(d, []).append(c)
    for dom, group in by_dom.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                ba, bb = a["fingerprint"]["claimed_identity"].get("signature"), b["fingerprint"]["claimed_identity"].get("signature")
                brand_a, brand_b = set(x.lower() for x in a["fingerprint"]["brand_references"]), set(x.lower() for x in b["fingerprint"]["brand_references"])
                if brand_a and brand_b and not brand_a & brand_b:
                    out.append(_c(f"brand-disagree:{dom}:{a['id']}:{b['id']}", "source_disagreement", [a["id"], b["id"]],
                                  f"{a['id']} attributes {dom} to {', '.join(a['fingerprint']['brand_references'])}", f"{a['id']}",
                                  f"{b['id']} attributes {dom} to {', '.join(b['fingerprint']['brand_references'])}", f"{b['id']}",
                                  [ref("incident", a["id"]), ref("incident", b["id"])], "The same infrastructure is used under different identities."))
    for (x, y), cos in text_sim.items():
        if cos >= 0.9:
            a = next(c for c in ctxs if c["id"] == x)
            b = next(c for c in ctxs if c["id"] == y)
            if a["observed_at"] and b["observed_at"] and abs((a["observed_at"] - b["observed_at"]).total_seconds()) > 24 * 3600:
                out.append(_c(f"dup-time:{x}:{y}", "conflicting_timestamps", [x, y], f"{x} reports the message at {a['observed_at']:%d %b %H:%M}", x,
                              f"{y} reports near-identical text at {b['observed_at']:%d %b %H:%M}", y, [ref("incident", x), ref("incident", y)],
                              "Either the message was sent more than once or one report's time is inaccurate."))
    return out


def hypothesis_contradictions(h: dict[str, Any], hid: str) -> list[dict[str, Any]]:
    out = []
    for i, c in enumerate(h["stages"].get("contradicting", [])):
        if c.get("weight", 0) >= 0.15:
            out.append(_c(f"hyp:{h['subject_key']}:{c.get('code', i)}", "weakens_hypothesis", h["incident_ids"], h["statement"], f"hypothesis {hid}",
                          c["text"], "contradicting evidence", c.get("refs", []), "This evidence weakens the hypothesis and is kept alongside it rather than discarded."))
    return out
