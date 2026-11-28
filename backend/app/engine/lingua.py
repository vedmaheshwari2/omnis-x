"""LINGUA — deterministic text and language analysis.

Input:  text (already privacy-masked)
Output: LinguaResult dict (language, urgency, communication type, identity claims, brand references,
        requested actions, sensitive-data requests, structure, tone, key terms)
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any

URL_TOKEN_RE = re.compile(r"(?i)\b(?:h[tx]{2}ps?://|www\.)\S+")

# ---------- language detection (script + stop-word scoring) ----------
STOPWORDS = {
    "English": {"the", "your", "you", "is", "to", "and", "of", "will", "be", "this", "please", "account", "has", "been", "for", "with", "now", "our"},
    "Spanish": {"su", "de", "la", "el", "en", "que", "ha", "sido", "para", "por", "cuenta", "usted", "los", "las", "una", "verifique"},
    "French": {"votre", "vous", "de", "le", "la", "est", "été", "pour", "les", "des", "compte", "une", "veuillez"},
    "Portuguese": {"sua", "você", "de", "foi", "para", "conta", "uma", "não", "com", "seu", "os", "as"},
    "German": {"ihr", "ihre", "sie", "der", "die", "das", "und", "ist", "wurde", "konto", "bitte", "mit"},
    "Indonesian": {"anda", "akun", "yang", "dan", "untuk", "telah", "dengan", "ini", "segera"},
    "Hinglish": {"aapka", "aapki", "hai", "hain", "karein", "kare", "turant", "ho", "jayega", "jaayega", "nahi", "aur", "ka", "ki", "ke", "mein"},
}
DEVANAGARI_WORDS = {
    "Hindi": {"है", "का", "के", "की", "में", "आपका", "आपके", "करें", "दिया", "जाएगा", "और", "तुरंत", "सूचना"},
    "Marathi": {"आहे", "तुमचे", "करा", "आणि", "होईल", "तुमच्या", "ला"},
}


def _script_counts(text: str) -> Counter:
    c: Counter = Counter()
    for ch in text:
        if not ch.isalpha():
            continue
        name = unicodedata.name(ch, "")
        if "DEVANAGARI" in name:
            c["Devanagari"] += 1
        elif "ARABIC" in name:
            c["Arabic"] += 1
        elif "CJK" in name:
            c["Han"] += 1
        elif "CYRILLIC" in name:
            c["Cyrillic"] += 1
        elif "BENGALI" in name:
            c["Bengali"] += 1
        elif "TAMIL" in name:
            c["Tamil"] += 1
        else:
            c["Latin"] += 1
    return c


LANG_CODES = {"English": "en", "Spanish": "es", "French": "fr", "Portuguese": "pt", "German": "de", "Indonesian": "id",
              "Hinglish": "hi-Latn", "Hindi": "hi", "Marathi": "mr", "Arabic": "ar", "Chinese": "zh", "Russian": "ru",
              "Bengali": "bn", "Tamil": "ta"}


def detect_language(text: str) -> dict[str, Any]:
    clean = URL_TOKEN_RE.sub(" ", text)
    scripts = _script_counts(clean)
    total = sum(scripts.values())
    if total < 8:
        return {"language": "unknown", "code": "und", "script": "unknown", "confidence": 0.0, "method": "insufficient text"}
    script, n = scripts.most_common(1)[0]
    share = n / total
    words = re.findall(r"[\w']+", clean.lower())
    if script == "Devanagari":
        scores = {lang: sum(w in vocab for w in words) for lang, vocab in DEVANAGARI_WORDS.items()}
        lang = max(scores, key=scores.get) if any(scores.values()) else "Hindi"
        conf = min(0.95, 0.6 + 0.08 * max(scores.values()) ) * share
        return {"language": lang, "code": LANG_CODES[lang], "script": "Devanagari", "confidence": round(conf, 2), "method": "script + stop-words"}
    mapping = {"Arabic": "Arabic", "Han": "Chinese", "Cyrillic": "Russian", "Bengali": "Bengali", "Tamil": "Tamil"}
    if script in mapping:
        lang = mapping[script]
        return {"language": lang, "code": LANG_CODES[lang], "script": script, "confidence": round(0.85 * share, 2), "method": "script"}
    scores = {lang: sum(w in vocab for w in words) for lang, vocab in STOPWORDS.items()}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_n = ranked[0]
    second_n = ranked[1][1]
    if best_n == 0:
        return {"language": "unknown", "code": "und", "script": "Latin", "confidence": 0.1, "method": "no stop-word evidence"}
    margin = (best_n - second_n) / max(best_n, 1)
    conf = min(0.95, 0.35 + 0.05 * best_n + 0.3 * margin)
    return {"language": best, "code": LANG_CODES[best], "script": "Latin", "confidence": round(conf, 2), "method": "stop-word scoring",
            "secondary": ranked[1][0] if second_n and margin < 0.5 else None}


# ---------- lexicons (multilingual, intentionally small and auditable) ----------
URGENCY_TERMS = [
    r"urgent", r"immediately", r"right away", r"within \d+ (?:hours?|hrs?|minutes?|days?)", r"\d+\s*(?:hours?|hrs)\b",
    r"suspend(?:ed|ion)?", r"blocked?", r"deactivat\w*", r"expire[sd]?", r"final (?:notice|warning|reminder)",
    r"last (?:chance|day)", r"act now", r"today only", r"avoid (?:losing|suspension|penalty)", r"will be (?:closed|cancelled|terminated)",
    r"turant", r"jaldi", r"band ho", r"cancel ho", r"तुरंत", r"24 घंटे", r"बंद", r"urgente", r"inmediatamente", r"suspendida",
    r"de inmediato", r"\d+\s*horas", r"cierre definitivo", r"immédiatement", r"suspendu", r"sofort", r"gesperrt", r"segera",
]
COMM_TYPES = {
    "account_security": [r"sign[- ]?in", r"login", r"log in", r"password", r"credentials?", r"unusual (?:activity|sign)", r"verify (?:your )?(?:account|identity)", r"re-?validat", r"suspend", r"cuenta", r"सत्यापन", r"खाता"],
    "payment_request": [r"pay(?:ment)?\b", r"fee", r"customs", r"invoice", r"rs\.? ?\d+", r"₹ ?\d+", r"\$ ?\d+", r"bank details", r"refund"],
    "delivery_notice": [r"parcel", r"package", r"deliver(?:y|ed)?", r"shipment", r"courier", r"re-?delivery"],
    "prize_or_offer": [r"won\b", r"winner", r"prize", r"reward", r"cashback", r"lottery", r"gift", r"scholarship", r"offer"],
    "job_offer": [r"job", r"hiring", r"salary", r"work from home", r"vacancy", r"recruit"],
    "announcement": [r"reminder", r"announcement", r"notice", r"registration closes", r"schedule", r"upgrade"],
    "callback_request": [r"call (?:us|now|immediately|karein)", r"contact (?:us|helpline)", r"helpline"],
}
IDENTITY_TYPES = {
    "university_office": [r"universit", r"examination cell", r"exam cell", r"registrar", r"admissions?", r"hostel office", r"campus", r"scholarship", r"student portal", r"छात्र"],
    "financial_institution": [r"\bbank\b", r"wallet", r"upi", r"credit card", r"kyc", r"banco", r"billetera", r"pago"],
    "delivery_service": [r"courier", r"logistics", r"parcel", r"post office", r"customs"],
    "government": [r"government", r"tax (?:department|portal)", r"ministry", r"police", r"income tax", r"municipal"],
    "tech_support": [r"it services", r"it helpdesk", r"helpdesk", r"tech support", r"security team", r"it team"],
    "employer_hr": [r"\bhr\b", r"human resources", r"payroll"],
}
CTA = {
    "click_link": [r"click", r"tap", r"visit", r"open the link", r"at h[tx]{2}ps?", r":\s*h[tx]{2}ps?://", r"go to", r"log ?in (?:at|through|via)", r"verifique (?:su identidad )?en", r"aquí"],
    "verify_account": [r"verify", r"re-?validat", r"confirm (?:your )?identity", r"confirm identity", r"सत्यापन", r"verifique"],
    "enter_credentials": [r"enter (?:your )?(?:password|credentials|login)", r"portal password", r"login credentials", r"verify (?:your )?credentials"],
    "make_payment": [r"pay\b", r"payment", r"transfer", r"fee of"],
    "call_number": [r"call\b", r"karein \[phone", r"contact .{0,20}\[phone", r"\[phone"],
    "scan_qr": [r"scan", r"qr"],
    "reply_message": [r"reply with", r"reply (?:yes|y)\b", r"respond with"],
    "download_file": [r"download", r"attached file", r"open the attachment"],
    "submit_details": [r"submit (?:your )?(?:bank|details|documents)", r"fill (?:in|out) the form", r"provide your"],
}
SENSITIVE = {
    "password": [r"password", r"credentials?", r"passcode"],
    "otp": [r"\botp\b", r"one[- ]time", r"verification code", r"\[code\]"],
    "bank_details": [r"bank details", r"account number", r"ifsc", r"routing number", r"card (?:number|details)", r"cvv"],
    "identity_documents": [r"aadhaar", r"passport", r"\bpan\b", r"id proof", r"national id", r"student id"],
    "payment": [r"customs fee", r"processing fee", r"pay (?:rs|₹|\$)", r"fee of", r"unpaid"],
}
REWARD_TERMS = [r"won\b", r"prize", r"reward", r"free", r"bonus", r"scholarship", r"cashback", r"congratulations"]
THREAT_TERMS = [r"suspend", r"blocked?", r"legal action", r"penalt", r"terminated", r"lose", r"losing", r"cancel", r"बंद"]
REASSURANCE_TERMS = [r"will never ask", r"never ask(?:s)? for", r"do not share", r"through the official portal", r"no action is required", r"report it to"]
GENERIC_GREETING = re.compile(r"(?i)\b(dear (?:customer|student|user|member|sir|madam|valued \w+|account holder|applicant)|hello (?:user|customer))\b")
PERSONAL_GREETING = re.compile(r"(?i)\b(dear|hi|hello) \[name\]")
MONEY_RE = re.compile(r"(?i)(?:rs\.?|inr|₹|\$|€|usd)\s?\d[\d,]*(?:\.\d+)?")
DEADLINE_RE = re.compile(r"(?i)(within \d+ ?(?:hours?|hrs?|days?|minutes?)|\d+ ?घंटे|by (?:today|tomorrow|tonight|\d{1,2} \w+)|closes on \d{1,2} \w+|before \d{1,2} \w+)")
DATE_MENTION_RE = re.compile(r"(?i)\b(\d{1,2})\s(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b(?:\s(\d{4}))?")
SIGNATURE_RE = re.compile(r"(?im)(?:^|\n)\s*(?:[-–—]\s*|regards,?\s*|sincerely,?\s*|thanks,?\s*)([A-Z][\w .&'-]{2,60})\s*$")

STOP_EN = set("a an the of to and or in on at for by with from is are was were be been will would can could your you our we us this that it as if not no do does please now all any have has had into than then there their them they he she his her its may might must should shall i me my".split())


def _hits(text: str, patterns: list[str]) -> list[str]:
    out = []
    for p in patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if m:
            out.append(m.group(0).lower())
    return out


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = URL_TOKEN_RE.sub(" <url> ", t)
    t = re.sub(r"\[[a-z •]+[^\]]*\]", " <masked> ", t)
    t = re.sub(r"\d+", " <num> ", t)
    t = re.sub(r"[^\w<>\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def key_terms(text: str, limit: int = 12) -> list[str]:
    words = [w for w in re.findall(r"[^\W\d_]{3,}", normalize(text)) if w not in STOP_EN and w not in {"url", "masked", "num"}]
    return [w for w, _ in Counter(words).most_common(limit)]


def analyze(text: str, claimed_org: str = "", known_brands: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    text = text or ""
    lower = text.lower()
    lang = detect_language(text)

    urgency_hits = _hits(lower, URGENCY_TERMS)
    urgency_score = min(1.0, len(urgency_hits) / 4)
    urgency_level = "none" if not urgency_hits else "low" if urgency_score < 0.3 else "medium" if urgency_score < 0.6 else "high"

    comm_scores = {k: _hits(lower, v) for k, v in COMM_TYPES.items()}
    ranked = sorted(comm_scores.items(), key=lambda kv: len(kv[1]), reverse=True)
    comm_type = ranked[0][0] if ranked[0][1] else "general_message"
    secondary_types = [k for k, v in ranked[1:] if len(v) >= 2]

    identity_scores = {k: _hits(lower, v) for k, v in IDENTITY_TYPES.items()}
    id_ranked = sorted(identity_scores.items(), key=lambda kv: len(kv[1]), reverse=True)
    identity_type = id_ranked[0][0] if id_ranked[0][1] else "unspecified"

    # brand references from the reference registry + the reporter's claimed organisation
    brands: list[dict[str, Any]] = []
    for b in known_brands or []:
        names = [b["name"], *b.get("aliases", [])]
        matched = [n for n in names if n and re.search(r"(?i)(?<!\w)" + re.escape(n) + r"(?!\w)", text)]
        if matched:
            brands.append({"name": b["name"], "matched": matched[0], "source": "reference registry", "confidence": 0.9})
    if claimed_org and not any(b["name"].lower() == claimed_org.lower() for b in brands):
        in_text = claimed_org.lower() in lower
        brands.append({"name": claimed_org, "matched": claimed_org if in_text else None,
                       "source": "text" if in_text else "reporter statement", "confidence": 0.8 if in_text else 0.5})

    # sentences that *warn* about sensitive requests ("we will never ask for your password") are not requests
    scan = " ".join(s for s in re.split(r"(?<=[.!?।])\s+|\n+", lower) if not _hits(s, REASSURANCE_TERMS) and not re.search(r"(?i)\bif you receive\b", s))
    cta = {k: _hits(scan, v) for k, v in CTA.items()}
    cta = {k: v for k, v in cta.items() if v}
    sensitive = {k: _hits(scan, v) for k, v in SENSITIVE.items()}
    sensitive = {k: v for k, v in sensitive.items() if v}
    reward = _hits(lower, REWARD_TERMS)
    threat = _hits(lower, THREAT_TERMS)
    reassurance = _hits(lower, REASSURANCE_TERMS)

    sentences = [s for s in re.split(r"(?<=[.!?।])\s+|\n+", text) if s.strip()]
    letters = [c for c in text if c.isalpha()]
    upper_ratio = (sum(c.isupper() for c in letters) / len(letters)) if letters else 0.0
    greeting = "personalised" if PERSONAL_GREETING.search(text) else "generic" if GENERIC_GREETING.search(text) else "none"
    signature = None
    sig = SIGNATURE_RE.findall(text)
    if sig:
        signature = sig[-1].strip()

    tone = []
    if threat:
        tone.append("threat/loss framing")
    if reward:
        tone.append("reward framing")
    if urgency_hits:
        tone.append("time pressure")
    if reassurance:
        tone.append("reassurance / safety guidance")
    if any(w in lower for w in ["examination cell", "registrar", "department", "office", "official"]):
        tone.append("authority claim")
    formality = "formal" if re.search(r"(?i)\b(dear|kindly|regards|sincerely|hereby|mandatory)\b", text) else "informal" if re.search(r"(?i)\b(hey|pls|plz|asap|karein)\b", text) else "neutral"

    dates = [{"day": int(d), "month": m[:3].lower(), "year": int(y) if y else None} for d, m, y in DATE_MENTION_RE.findall(text)]

    return {
        "language": lang,
        "urgency": {"level": urgency_level, "score": round(urgency_score, 2), "triggers": urgency_hits},
        "communication_type": comm_type,
        "secondary_types": secondary_types,
        "communication_evidence": comm_scores.get(comm_type, []),
        "identity_type": identity_type,
        "identity_evidence": identity_scores.get(identity_type, []),
        "brands": brands,
        "calls_to_action": sorted(cta.keys()),
        "cta_evidence": cta,
        "sensitive_requests": sorted(sensitive.keys()),
        "sensitive_evidence": sensitive,
        "tone": tone,
        "formality": formality,
        "reassurance": reassurance,
        "structure": {
            "characters": len(text),
            "sentences": len(sentences),
            "uppercase_ratio": round(upper_ratio, 3),
            "exclamations": text.count("!"),
            "greeting": greeting,
            "signature": signature,
            "has_money_amount": bool(MONEY_RE.search(text)),
            "money_mentions": MONEY_RE.findall(text)[:5],
            "deadline": (DEADLINE_RE.search(text).group(0) if DEADLINE_RE.search(text) else None),
            "length_bucket": "short" if len(text) < 200 else "medium" if len(text) < 800 else "long",
        },
        "date_mentions": dates,
        "key_terms": key_terms(text),
        "normalized": normalize(text),
    }
