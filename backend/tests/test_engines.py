"""Unit tests for the deterministic specialist engines."""
from datetime import datetime

from app.engine import coincidence, dna as dnamod, lingua, nexus, privacy, sentinel, veritas
from app.engine.similarity import TextIndex, dna_similarity

REF = [{"id": "REF-1", "name": "Kestrel Valley University", "aliases": ["KVU"], "official_domains": ["kvu.example"], "official_emails": [],
        "communication_policies": ["KVU never asks for passwords by email or SMS."]}]


# ---------------------------------------------------------------- privacy
def test_privacy_masks_phone_email_name_card_otp():
    text = ("To: Priya Sharma <priya@gmail.com>\nDear Rahul Verma, call +44 7700 900461 now. Your OTP is 482913. "
            "Card 4111 1111 1111 1111. Contact helpdesk.verify@gmail.com")
    dets = privacy.detect(text, {})
    types = {d["type"] for d in dets}
    assert {"phone", "otp", "payment_card", "recipient_email", "personal_email", "person_name"} <= types
    masked = privacy.apply(text, dets)
    for secret in ("900461", "482913", "4111 1111 1111 1111", "priya@gmail.com", "Rahul Verma", "helpdesk.verify@gmail.com"):
        assert secret not in masked
    assert "[PHONE •••61]" in masked


def test_privacy_preserves_hashes_and_respects_decisions():
    text = "Call +44 7700 900461 or write to scam.desk@gmail.com"
    dets = privacy.detect(text, {})
    kept = privacy.preserved_indicators(dets)
    assert {k["type"] for k in kept} == {"phone_hash", "email_hash"}
    assert all("900461" not in k["normalized"] for k in kept)
    phone = next(d for d in dets if d["type"] == "phone")
    unmasked = privacy.apply(text, dets, {phone["id"]: False})
    assert "+44 7700 900461" in unmasked
    summary = privacy.summarize(dets)
    assert all("original" not in item for item in summary["items"])  # originals never persisted


def test_generic_salutations_are_not_names():
    assert not [d for d in privacy.detect("Dear Customer, Dear Student, hello", {}) if d["type"] == "person_name"]


def test_luhn_rejects_random_digits():
    assert not [d for d in privacy.detect("Order 1234 5678 9012 3456", {}) if d["type"] == "payment_card"]


# ---------------------------------------------------------------- lingua
def test_language_detection():
    assert lingua.detect_language("Your account has been suspended. Please verify your account now.")["language"] == "English"
    assert lingua.detect_language("आपका छात्र पोर्टल खाता 24 घंटे में बंद कर दिया जाएगा।")["language"] == "Hindi"
    assert lingua.detect_language("Su cuenta ha sido suspendida. Verifique su identidad para la cuenta.")["language"] == "Spanish"
    assert lingua.detect_language("Aapka hostel allotment cancel ho jayega, turant call karein")["language"] == "Hinglish"
    assert lingua.detect_language("hi")["language"] == "unknown"


def test_reassurance_is_not_a_sensitive_request():
    a = lingua.analyze("KVU will never ask for your password by email. Please log in through the official portal.", "", REF)
    assert "password" not in a["sensitive_requests"]
    b = lingua.analyze("Enter your password at the link within 24 hours or your account will be suspended.", "", REF)
    assert "password" in b["sensitive_requests"] and b["urgency"]["level"] in ("medium", "high")


# ---------------------------------------------------------------- sentinel (offline URL analysis)
def test_url_extraction_refang_and_defang():
    urls = sentinel.extract_urls("Visit hxxps://kvu-student-verify[.]example/login now")
    assert urls == ["https://kvu-student-verify.example/login"]
    assert sentinel.defang(urls[0]) == "hxxps://kvu-student-verify[.]example/login"


def test_lookalike_and_official_detection():
    a = sentinel.analyze_url("https://kvu-student-verify.example/login", REF)
    assert a["lookalikes"] and a["official_match"] is None
    assert any(o["code"] == "reserved_tld" for o in a["observations"])
    b = sentinel.analyze_url("https://portal.kvu.example", REF)
    assert b["official_match"] and not b["lookalikes"]
    assert a["reputation"]["available"] is False


def test_sentinel_never_touches_network(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(AssertionError("DNS used")))
    sentinel.analyze_url("https://example-suspicious.test/login", REF)


# ---------------------------------------------------------------- DNA & similarity
def _ctx(iid, text, observed=None, claimed=""):
    L = lingua.analyze(text, claimed, REF)
    urls = [sentinel.analyze_url(u, REF) for u in sentinel.extract_urls(text)]
    inds = [{"id": n, "type": "domain", "normalized": u["registered_domain"], "value": u["registered_domain"], "evidence_id": None, "details": {}} for n, u in enumerate(urls)]
    cat, why = dnamod.detect_category(L, urls, any(u["official_match"] for u in urls))
    d = dnamod.build({"observed_at": observed, "submitted_at": observed, "source_type": "sms", "category": "unknown"}, L, urls, [], inds, cat)
    return {"id": iid, "fingerprint": d["fingerprint"], "indicators": inds, "observed_at": observed, "legit": cat == "likely_legitimate_notice",
            "unknowns": d["unknowns"], "text": text, "evidence_ids": [], "image_evidence_ids": [], "source_type": "sms", "investigation_id": None}, d, L, urls, cat, why


def test_dna_lists_unknowns_instead_of_guessing():
    ctx, d, *_ = _ctx("A", "Your KVU account will be suspended within 24 hours. Verify at https://kvu-x-verify.example/login")
    attrs = {u["attribute"] for u in d["unknowns"]}
    assert "visual" in attrs and "temporal.observed_at" in attrs and "url_reputation" in attrs
    assert d["attribute_confidence"]["visual"]["score"] == 0.0


def test_dna_similarity_excludes_unknown_dimensions():
    a, *_ = _ctx("A", "KVU: verify your account at https://kvu-a.example/login within 24 hours")
    b, *_ = _ctx("B", "KVU: verify your account at https://kvu-b.example/login within 24 hours")
    s = dna_similarity(a["fingerprint"], b["fingerprint"])
    assert s["dimensions"]["visual"]["status"] == "unknown" and s["coverage"] < 1


def test_generic_wording_does_not_create_relationship():
    a, *_ = _ctx("A", "Dear customer, your account has been suspended. Verify your account within 24 hours: https://alpha-bank-verify.example", datetime(2026, 1, 1), "Alpha Bank")
    b, *_ = _ctx("B", "Dear customer, your account has been suspended. Verify your account within 24 hours: https://parcel-zeta-pay.example", datetime(2026, 3, 1), "Zeta Post")
    idx = TextIndex({"A": a["text"], "B": b["text"], "C": "unrelated text about a meeting tomorrow", "D": "lunch menu for friday"})
    pf = nexus.pair_features(a, b, idx, nexus.corpus_stats([a, b]))
    assert not nexus.decide(pf["features"])["create"]
    contras = coincidence.pair_contradictions(a, b, pf["features"])
    alts = coincidence.alternatives(a, b, pf["features"], pf["text"], pf["dna"])
    res = coincidence.assess(a, b, pf, contras, alts)
    assert res["assessment"] in ("weak_possible", "insufficient_information")
    assert any(x["explanation"].startswith("Coincidental") or x["explanation"].startswith("Common template") for x in alts)


def test_shared_domain_creates_observed_relationship_with_evidence():
    a, *_ = _ctx("A", "KVU: verify credentials at https://kvu-verify.example/login", datetime(2026, 1, 1))
    b, *_ = _ctx("B", "Different wording entirely, see kvu-verify.example/portal", datetime(2026, 1, 2))
    idx = TextIndex({"A": a["text"], "B": b["text"]})
    pf = nexus.pair_features(a, b, idx, nexus.corpus_stats([a, b]))
    dec = nexus.decide(pf["features"])
    assert dec["create"] and dec["nature"] == "observed"
    sc = nexus.score(pf["features"], [], [])
    assert sc["level"] in ("moderate", "high") and sc["score"] <= 0.78  # unverified ceiling
    assert any(f["refs"] for f in pf["features"] if f["kind"] == "observed")


def test_self_challenge_lowers_or_keeps_confidence_and_records_both():
    ctx, d, L, urls, cat, why = _ctx("A", "KVU will never ask for your password. Log in through the official portal https://portal.kvu.example", None, "Kestrel Valley University")
    assert cat == "likely_legitimate_notice"
    ctx2, d2, L2, urls2, cat2, why2 = _ctx("B", "KVU: your account will be suspended within 24 hours. Enter your password at https://kvu-login-verify.example", None, "Kestrel Valley University")
    h = veritas.classify_incident(ctx2, L2, urls2, [], cat2, why2, REF)
    assert cat2 == "credential_phishing"
    assert h["score"] <= h["initial"]
    assert h["stages"]["alternatives"] and h["stages"]["missing"]
    assert h["level"] != "very_high"  # unverified


def test_confirmation_raises_ceiling():
    ctx, d, L, urls, cat, why = _ctx("A", "KVU will never ask for your password. Log in through the official portal https://portal.kvu.example", None, "Kestrel Valley University")
    base = veritas.classify_incident(ctx, L, urls, [], cat, why, REF)
    conf = veritas.classify_incident(ctx, L, urls, [], cat, why, REF, confirmation={"outcome": "confirmed_sent", "note": "phoned registrar", "gap_id": "GAP-1"})
    assert conf["score"] > base["score"]
    assert any(s["kind"] == "verification" for s in conf["stages"]["supporting"])


def test_severity_and_confidence_are_independent():
    L = lingua.analyze("Enter your password and bank details at https://kvu-pay-verify.example within 24 hours or lose your account", "", REF)
    urls = [sentinel.analyze_url(u, REF) for u in sentinel.extract_urls("https://kvu-pay-verify.example")]
    sev = veritas.assess_severity(L, urls, "credential_phishing", 0, 120)
    assert sev["level"] in ("high", "critical") and "note" in sev
