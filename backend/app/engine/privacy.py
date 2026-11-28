"""Privacy guard: detects personal information and produces a reviewable masking plan.

Design principle: separate *personal information* (masked) from *analytical indicators*
(kept, or kept as salted hashes so incidents can still be correlated).
"""
from __future__ import annotations

import re
from typing import Any

from .common import private_hash

FREEMAIL = {
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "proton.me",
    "protonmail.com", "aol.com", "yandex.com", "mail.com", "gmx.com", "rediffmail.com", "zoho.com",
}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<![\w/.-])(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{3,6}(?![\w/.-])")
CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
GOV_ID_RE = re.compile(r"(?<![\d ])\d{4}\s\d{4}\s\d{4}(?!\s?\d)")  # 12-digit national-ID style
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
OTP_RE = re.compile(r"(?i)\b(?:otp|one[- ]time (?:password|code)|verification code|code)\s*(?:is|:)?\s*(\d{4,8})\b")
NAME_CTX_RE = re.compile(
    r"\b(?:Dear|Hi|Hello|Hey|Attn:?|Name:|Mr\.?|Mrs\.?|Ms\.?|Dr\.?)\s+((?:[A-Z][a-z]+)(?:\s+[A-Z][a-z]+){0,2})"
)
TO_HEADER_RE = re.compile(r"(?im)^(to|cc):\s*(.+)$")

GENERIC_SALUTATIONS = {
    "Customer", "Student", "User", "Sir", "Madam", "Member", "Client", "Valued", "Account", "Applicant",
    "Team", "All", "Everyone", "Friend", "Beneficiary", "Holder", "Candidate", "Staff", "Employee",
}


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _mask_phone(p: str) -> str:
    digits = re.sub(r"\D", "", p)
    return f"[PHONE •••{digits[-2:]}]" if len(digits) >= 2 else "[PHONE]"


def _mask_email(e: str) -> str:
    local, _, domain = e.partition("@")
    return f"{local[:1]}•••@{domain}"


def detect(text: str, settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return non-overlapping detections in order. Each detection says what will be masked and
    what analytical value (if any) is preserved."""
    settings = settings or {}
    found: list[dict[str, Any]] = []

    def add(kind: str, start: int, end: int, original: str, masked: str, reason: str, enabled: bool, keeps: str = "") -> None:
        for d in found:
            if not (end <= d["start"] or start >= d["end"]):
                return
        found.append({
            "id": f"pii-{len(found) + 1}", "type": kind, "start": start, "end": end, "original": original,
            "masked": masked, "reason": reason, "mask": enabled, "preserves": keeps,
        })

    recipient_emails: set[str] = set()
    for m in TO_HEADER_RE.finditer(text):
        for e in EMAIL_RE.findall(m.group(2)):
            recipient_emails.add(e.lower())

    for m in OTP_RE.finditer(text):
        add("otp", m.start(1), m.end(1), m.group(1), "[CODE]", "One-time codes are secrets and have no analytical value.", True)
    for m in CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            add("payment_card", m.start(), m.end(), m.group(), f"[CARD ••••{digits[-4:]}]", "Passes the Luhn check used by payment cards.", settings.get("mask_financial_numbers", True))
    for m in GOV_ID_RE.finditer(text):
        add("government_id", m.start(), m.end(), m.group(), "[ID NUMBER]", "Looks like a national identity number.", settings.get("mask_financial_numbers", True))
    for m in PAN_RE.finditer(text):
        add("tax_id", m.start(), m.end(), m.group(), "[TAX ID]", "Looks like a tax identification number.", settings.get("mask_financial_numbers", True))
    for m in EMAIL_RE.finditer(text):
        e = m.group()
        domain = e.split("@")[1].lower()
        is_recipient = e.lower() in recipient_emails
        if is_recipient:
            add("recipient_email", m.start(), m.end(), e, "[RECIPIENT EMAIL]", "Address of the person who received the message.", True)
        elif domain in FREEMAIL:
            # A free-mail sender address can be a meaningful indicator; it is kept as a salted hash.
            add("personal_email", m.start(), m.end(), e, _mask_email(e),
                "Free-mail address may belong to a private individual.", settings.get("mask_personal_emails", True),
                keeps="salted hash kept for correlation")
    for m in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 8 <= len(digits) <= 15 and not re.fullmatch(r"(19|20)\d{6}", digits):
            add("phone", m.start(), m.end(), m.group().strip(), _mask_phone(m.group()),
                "Phone numbers can identify people.", settings.get("mask_phone_numbers", True),
                keeps="salted hash kept for correlation")
    for m in NAME_CTX_RE.finditer(text):
        name = m.group(1)
        first = name.split()[0]
        if first in GENERIC_SALUTATIONS:
            continue
        add("person_name", m.start(1), m.end(1), name, "[NAME]", "Personal name used in a greeting or form field.", settings.get("mask_names", True))
    for m in TO_HEADER_RE.finditer(text):
        val = m.group(2)
        name_part = EMAIL_RE.sub("", val).strip(" <>\"',")
        if name_part and re.match(r"^[A-Z][a-z]+(\s[A-Z][a-z]+)*$", name_part):
            idx = text.find(name_part, m.start(2))
            add("person_name", idx, idx + len(name_part), name_part, "[NAME]", "Recipient name in a header.", settings.get("mask_names", True))

    found.sort(key=lambda d: d["start"])
    return found


def apply(text: str, detections: list[dict[str, Any]], decisions: dict[str, bool] | None = None) -> str:
    """Apply masking. `decisions` maps detection id -> mask? (user review overrides)."""
    decisions = decisions or {}
    out, cursor = [], 0
    for d in sorted(detections, key=lambda x: x["start"]):
        should = decisions.get(d["id"], d["mask"])
        out.append(text[cursor:d["start"]])
        out.append(d["masked"] if should else text[d["start"]:d["end"]])
        cursor = d["end"]
    out.append(text[cursor:])
    return "".join(out)


def preserved_indicators(detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Analytical indicators that survive masking as salted hashes."""
    out = []
    for d in detections:
        if d["type"] == "phone":
            digits = re.sub(r"\D", "", d["original"])
            out.append({"type": "phone_hash", "value": d["masked"], "normalized": private_hash(digits[-10:]),
                        "details": {"note": "Salted hash of the last 10 digits. The number itself is not stored."}})
        elif d["type"] == "personal_email":
            out.append({"type": "email_hash", "value": d["masked"], "normalized": private_hash(d["original"].lower()),
                        "details": {"note": "Salted hash of a free-mail address. The address itself is not stored.",
                                    "domain": d["original"].split("@")[1].lower()}})
    return out


def summarize(detections: list[dict[str, Any]], decisions: dict[str, bool] | None = None) -> dict[str, Any]:
    decisions = decisions or {}
    counts: dict[str, int] = {}
    masked = 0
    for d in detections:
        counts[d["type"]] = counts.get(d["type"], 0) + 1
        if decisions.get(d["id"], d["mask"]):
            masked += 1
    return {
        "detected": len(detections), "masked": masked, "by_type": counts,
        # never persist originals
        "items": [{k: v for k, v in d.items() if k != "original"} | {"mask": decisions.get(d["id"], d["mask"])} for d in detections],
    }
