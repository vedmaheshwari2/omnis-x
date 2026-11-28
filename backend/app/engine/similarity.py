"""Similarity calculations (deterministic).

* Text: TF-IDF over word uni/bi-grams with a *background corpus of generic scam phrasing*, so common
  wording contributes little and distinctive wording contributes a lot.
* DNA: weighted per-dimension comparison; unknown dimensions are excluded, not guessed.
* Distinctiveness: how informative a shared characteristic is.

Optional sentence embeddings (OMNIS_EMBEDDINGS_MODEL + sentence-transformers) can replace the text
vectoriser; the rest of the pipeline is unchanged.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from typing import Any

from .lingua import STOP_EN, normalize
from .spectra import hamming

# Phrases that appear across huge numbers of unrelated scams and legitimate notices.
GENERIC_PHRASES = [
    "dear customer", "dear student", "dear user", "your account", "your account has been suspended", "verify your account",
    "verify your identity", "click the link", "click the link below", "within 24 hours", "within <num> hours", "<num> hours",
    "avoid suspension", "act now", "limited time", "immediately", "kindly", "update your details", "update your kyc",
    "your package", "could not be delivered", "you have won", "congratulations", "do not share your otp", "for your security",
    "unusual activity", "unusual sign in", "confirm your identity", "login to your account", "log in", "thank you",
    "customer care", "support team", "official", "important notice", "urgent", "your parcel", "pay now", "reply stop",
    "has been suspended", "will be suspended", "account will be", "to avoid", "your password", "security alert",
    "exam registration", "student portal", "registration closes", "re validate", "verify credentials", "verify now",
    "su cuenta", "ha sido suspendida", "verifique su identidad", "aapka", "turant", "karein",
    "dear customer your account has been suspended verify your account within 24 hours", "click here", "login now", "update now",
    "has been temporarily", "temporarily suspended", "to avoid losing", "your account will be", "action required", "confirm now",
    "your account is", "dear valued customer", "account verification", "within <num> hours to avoid", "hours <url>", "now <url>",
]
def tokens(text: str) -> list[str]:
    words = [w for w in normalize(text).split() if w not in STOP_EN or w in {"your", "now"}]
    words = [w for w in words if len(w) > 1]
    return words + [" ".join(words[i:i + 2]) for i in range(len(words) - 1)]


# Generic phrases are tokenised exactly like evidence text, so every uni/bi-gram they produce is "generic".
_GENERIC_SET: set[str] = set()
for _p in GENERIC_PHRASES:
    _GENERIC_SET.update(tokens(_p))


def is_generic(term: str) -> bool:
    return term in _GENERIC_SET or term in {"<url>", "<num>", "<masked>"} or all(t in STOP_EN or t in {"<num>", "<url>", "<masked>"} for t in term.split())


class TextIndex:
    """Corpus-level TF-IDF index with generic-phrase down-weighting."""

    def __init__(self, docs: dict[str, str]):
        self.ids = list(docs)
        self.toks = {i: tokens(t) for i, t in docs.items()}
        n = max(1, len(docs))
        df: Counter = Counter()
        for tk in self.toks.values():
            df.update(set(tk))
        self.df = df
        self.n = n
        self.vecs: dict[str, dict[str, float]] = {}
        for i, tk in self.toks.items():
            tf = Counter(tk)
            vec = {}
            for term, c in tf.items():
                idf = math.log((1 + n) / (1 + df[term])) + 1
                w = (1 + math.log(c)) * idf * (0.15 if is_generic(term) else 1.0) * (1.3 if " " in term else 1.0)
                vec[term] = w
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.vecs[i] = {k: v / norm for k, v in vec.items()}

    def cosine(self, a: str, b: str) -> float:
        va, vb = self.vecs.get(a, {}), self.vecs.get(b, {})
        if len(va) > len(vb):
            va, vb = vb, va
        return sum(v * vb.get(k, 0.0) for k, v in va.items())

    def shared_terms(self, a: str, b: str, limit: int = 10) -> list[dict[str, Any]]:
        va, vb = self.vecs.get(a, {}), self.vecs.get(b, {})
        shared = []
        for term in set(va) & set(vb):
            if term in {"<url>", "<num>", "<masked>"}:
                continue
            contrib = va[term] * vb[term]
            doc_share = self.df[term] / self.n
            generic = is_generic(term)
            distinct = "generic" if generic else ("common in this corpus" if doc_share > 0.5 and self.n >= 4 else "distinctive")
            shared.append({"term": term, "contribution": round(contrib, 4), "generic": generic, "distinctiveness": distinct,
                           "doc_share": round(doc_share, 2), "reason": _term_reason(term, generic, doc_share, self.n)})
        shared.sort(key=lambda s: (s["distinctiveness"] == "distinctive", " " in s["term"], s["contribution"]), reverse=True)
        return shared[:limit]


def _term_reason(term: str, generic: bool, share: float, n: int) -> str:
    if generic:
        return "Appears in OMNIS's background list of wording common to many unrelated scams and legitimate notices."
    if share > 0.5 and n >= 4:
        return f"Present in {share:.0%} of incidents in this corpus, so it does not single out these two."
    return f"Present in only {share:.0%} of incidents and absent from the generic-phrase background."


def text_similarity(index: TextIndex, a: str, b: str) -> dict[str, Any]:
    cos = index.cosine(a, b)
    shared = index.shared_terms(a, b, 12)
    total = sum(s["contribution"] for s in shared) or 1e-9
    distinct = sum(s["contribution"] for s in shared if s["distinctiveness"] == "distinctive")
    return {"cosine": round(cos, 3), "distinctive_share": round(distinct / total, 2) if shared else 0.0, "shared_terms": shared}


# ------------------------------------------------------------------ DNA comparison
def _jac(a: list | set, b: list | set) -> float | None:
    a, b = set(a or []), set(b or [])
    if not a and not b:
        return None
    return len(a & b) / len(a | b)


URG = ["none", "low", "medium", "high"]


def dna_similarity(fa: dict[str, Any], fb: dict[str, Any]) -> dict[str, Any]:
    dims: dict[str, dict[str, Any]] = {}

    def put(name: str, score: float | None, weight: float, a: Any, b: Any, note: str = "") -> None:
        dims[name] = {"score": None if score is None else round(score, 2), "weight": weight, "a": a, "b": b, "note": note,
                      "status": "unknown" if score is None else "same" if score >= 0.99 else "partial" if score > 0 else "different"}

    la, lb = fa["language"]["code"], fb["language"]["code"]
    put("language", None if "und" in (la, lb) else float(la == lb), 0.5, fa["language"]["primary"], fb["language"]["primary"])
    ca, cb = fa["communication"]["type"], fb["communication"]["type"]
    put("communication_type", 1.0 if ca == cb else 0.5 if ca in fb["communication"]["secondary"] or cb in fa["communication"]["secondary"] else 0.0, 1.0, ca, cb)
    ua, ub = fa["urgency"]["level"], fb["urgency"]["level"]
    put("urgency", 1 - abs(URG.index(ua) - URG.index(ub)) / 3, 0.5, ua, ub)
    ia, ib = fa["claimed_identity"]["type"], fb["claimed_identity"]["type"]
    put("claimed_identity", None if "unspecified" in (ia, ib) else float(ia == ib), 1.0, ia, ib)
    put("brand_references", _jac([x.lower() for x in fa["brand_references"]], [x.lower() for x in fb["brand_references"]]), 1.5, fa["brand_references"], fb["brand_references"])
    put("requested_actions", _jac(fa["requested_actions"], fb["requested_actions"]), 1.0, fa["requested_actions"], fb["requested_actions"])
    put("sensitive_requests", _jac(fa["sensitive_requests"], fb["sensitive_requests"]), 1.2, fa["sensitive_requests"], fb["sensitive_requests"])
    da, db_ = fa["url"]["registered_domains"], fb["url"]["registered_domains"]
    if not da and not db_:
        put("url_infrastructure", None, 1.5, da, db_, "neither incident contains a URL")
    else:
        s = _jac(da, db_) or 0.0
        if s == 0 and set(fa["url"]["lookalike_of"]) & set(fb["url"]["lookalike_of"]):
            s = 0.6
        elif s == 0 and set(fa["url"]["tlds"]) & set(fb["url"]["tlds"]):
            s = 0.15
        put("url_infrastructure", s, 1.5, da, db_)
    va, vb = fa["visual"], fb["visual"]
    if va.get("available") and vb.get("available"):
        hd = hamming(va.get("perceptual_hash") or "", vb.get("perceptual_hash") or "")
        put("visual", max(0.0, 1 - hd / 32), 1.0, va.get("layout"), vb.get("layout"), f"perceptual-hash distance {hd}/64")
    else:
        put("visual", None, 1.0, va.get("layout") if va.get("available") else None, vb.get("layout") if vb.get("available") else None, "visual evidence missing for at least one incident")
    ta, tb = fa["temporal"]["observed_at"], fb["temporal"]["observed_at"]
    if ta and tb:
        hours = abs((datetime.fromisoformat(ta) - datetime.fromisoformat(tb)).total_seconds()) / 3600
        put("temporal", 1.0 if hours < 24 else 0.6 if hours < 72 else 0.3 if hours < 168 else 0.0, 0.5, ta, tb, f"{hours:.0f} hours apart")
    else:
        put("temporal", None, 0.5, ta, tb, "observation time unknown")
    put("source_type", float(fa["source"]["type"] == fb["source"]["type"]), 0.3, fa["source"]["type"], fb["source"]["type"])
    put("greeting_style", float(fa["communication"]["greeting"] == fb["communication"]["greeting"]), 0.3, fa["communication"]["greeting"], fb["communication"]["greeting"])

    known = [d for d in dims.values() if d["score"] is not None]
    wsum = sum(d["weight"] for d in known) or 1.0
    overall = sum(d["score"] * d["weight"] for d in known) / wsum
    coverage = sum(d["weight"] for d in known) / sum(d["weight"] for d in dims.values())
    # intent = what the message tries to make the recipient do, independent of wording/language
    intent_dims = ["communication_type", "requested_actions", "sensitive_requests", "claimed_identity", "urgency"]
    ik = [dims[d] for d in intent_dims if dims[d]["score"] is not None]
    intent = sum(d["score"] * d["weight"] for d in ik) / (sum(d["weight"] for d in ik) or 1.0)
    return {"overall": round(overall, 3), "intent": round(intent, 3), "coverage": round(coverage, 2), "dimensions": dims,
            "note": "High similarity does not establish common origin."}


def sanitize_hint(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()
