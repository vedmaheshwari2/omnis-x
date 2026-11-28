"""API-level tests: intake, analysis pipeline, investigations, reports, privacy, security, fallbacks."""
import io

from PIL import Image

from conftest import H, submit

PHISH = "KVU Alert: your student portal will be suspended within 24 hours. Verify your credentials at hxxps://kvu-verify-now[.]example/login -KVU IT Services"


def test_system_status_reports_fallbacks(client):
    s = client.get("/api/system/status").json()
    assert s["ai"]["configured"] is False and s["ai"]["mode"] == "deterministic"
    assert s["url_reputation"]["available"] is False
    assert s["auth"] == "demo"


def test_incident_creation_and_full_analysis(client):
    res = submit(client, PHISH, title="SMS phishing", claimed_org="Kestrel Valley University", observed_at="2026-11-10T08:00:00")
    inc = res["incident"]
    assert inc["id"].startswith("INC-")
    assert [s["key"] for s in res["stages"]] == ["ingestion", "text", "ocr", "indicators", "dna", "comparison", "relationships", "contradictions", "confidence", "summary"]
    assert inc["detected_category"] == "credential_phishing"
    # three separate measures
    assert inc["severity"] in ("high", "medium", "critical") and inc["confidence_level"] and inc["completeness_level"]
    assert any(i["type"] == "domain" for i in inc["indicators"])
    assert inc["dna"]["fingerprint"]["language"]["primary"] == "English"
    ep = inc["epistemic"]
    for k in ("observed", "derived", "interpretations", "hypotheses", "unknowns", "contradicting", "confidence", "verification"):
        assert k in ep
    assert inc["classification"]["history"][0]["stage"] == "initial" and inc["classification"]["history"][1]["stage"] == "challenged"
    assert inc["analysis"]["recommended_actions"]


def test_incident_validation(client):
    st = client.post("/api/intake/stage", data={"text": "x" * 20}, headers=H).json()
    r = client.post("/api/intake/commit", json={"token": st["token"], "title": ""}, headers=H)
    assert r.status_code == 400 and "title" in r.json()["detail"].lower()
    r = client.post("/api/intake/commit", json={"token": st["token"], "title": "ok", "source_type": "telepathy"}, headers=H)
    assert r.status_code == 400
    r = client.post("/api/intake/commit", json={"token": "../../etc", "title": "ok"}, headers=H)
    assert r.status_code == 400
    r = client.post("/api/intake/stage", files=[("files", ("evil.exe", b"MZ\x90\x00binary", "application/octet-stream"))], headers=H)
    assert r.status_code == 400 and "Unsupported" in r.json()["detail"]
    r = client.post("/api/intake/stage", files=[("files", ("fake.png", b"not really a png", "image/png"))], headers=H)
    assert r.status_code == 400


def test_privacy_preview_and_masking_persisted(client):
    text = "Dear Priya Patel, call +44 7700 900123 to verify. hxxps://kvu-verify-now[.]example"
    st = client.post("/api/intake/stage", data={"text": text}, headers=H).json()
    types = {d["type"] for d in st["privacy"]["detections"]}
    assert {"phone", "person_name"} <= types
    phone = next(d for d in st["privacy"]["detections"] if d["type"] == "phone")
    prev = client.post("/api/intake/preview-mask", json={"token": st["token"], "decisions": {}}, headers=H).json()
    assert "900123" not in prev["items"][0]["masked"]
    res = client.post("/api/intake/commit", json={"token": st["token"], "title": "privacy", "source_type": "sms"}, headers=H).json()
    inc = res["incident"]
    assert "900123" not in inc["content_text"] and "Priya Patel" not in inc["content_text"]
    assert any(i["type"] == "phone_hash" for i in inc["indicators"])
    assert phone["id"]
    st2 = client.post("/api/intake/stage", data={"text": "x" * 30}, headers=H).json()
    r2 = client.post("/api/intake/commit", json={"token": st2["token"], "title": "Dear Priya Patel call +44 7700 900123"}, headers=H).json()
    assert "Priya Patel" not in r2["incident"]["title"] and "900123" not in r2["incident"]["title"]


def test_relationship_with_evidence_and_graph(client):
    a = submit(client, PHISH, title="A", observed_at="2026-11-10T08:00:00")["incident_id"]
    b = submit(client, "Exam cell: re-validate at https://kvu-verify-now.example/portal immediately", title="B", source_type="email", observed_at="2026-11-10T12:00:00")["incident_id"]
    rels = client.get("/api/relationships").json()
    assert len(rels) == 1
    r = rels[0]
    assert {r["source_id"], r["target_id"]} == {a, b} and r["nature"] == "observed"
    for key in ("rel_type", "supporting", "confidence_level", "source_incidents", "created_at", "explanation", "verification_status", "contradicting"):
        assert key in r
    assert r["supporting"] and r["coincidence"]["assessment"] in ("supported", "unresolved")
    g = client.get("/api/graph").json()
    rel_edges = [e for e in g["edges"] if e["kind"] == "relationship"]
    assert rel_edges and rel_edges[0]["style"] == "solid" and rel_edges[0]["explanation"]
    assert all(e["explanation"] for e in g["edges"])  # never unexplained connections


def test_generic_only_pair_is_suppressed_not_linked(client):
    submit(client, "Dear customer, your account has been suspended. Verify your account within 24 hours.", title="G1", claimed_org="Alpha Bank")
    submit(client, "Dear customer, your account has been suspended. Verify your account within 24 hours!", title="G2", claimed_org="Zeta Wallet")
    assert client.get("/api/relationships").json() == [] or all(r["nature"] == "inferred" for r in client.get("/api/relationships").json())
    cand = client.get("/api/coincidence/candidates").json()
    assert cand["suppressed"] or cand["relationships"]


def test_human_review_and_hypothesis_history(client):
    submit(client, PHISH, title="A", observed_at="2026-11-10T08:00:00")
    submit(client, "Re-validate at https://kvu-verify-now.example/portal", title="B", observed_at="2026-11-10T09:00:00")
    rel = client.get("/api/relationships").json()[0]
    r = client.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "reject", "reasoning": "Different context"}, headers=H)
    assert r.status_code == 200
    rel2 = client.get(f"/api/relationships/{rel['id']}").json()
    assert rel2["verification_status"] == "rejected"
    assert rel2["hypothesis"]["history"][-1]["stage"] == "human_review"
    assert client.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "maybe"}, headers=H).status_code == 400
    assert client.post("/api/reviews", json={"target_type": "hypothesis", "target_id": "HYP-9999", "decision": "accept"}, headers=H).status_code == 404
    g = client.get("/api/graph").json()
    assert not [e for e in g["edges"] if e["kind"] == "relationship"]  # rejected hidden by default
    assert [e for e in client.get("/api/graph?include_rejected=true").json()["edges"] if e["kind"] == "relationship"]
    types = {e["type"] for e in client.get("/api/timeline").json()["events"]}
    assert {"incident_submitted", "relationship_proposed", "relationship_challenged", "relationship_rejected"} <= types


EMAIL_NO_HEADERS = """From: "KVU Exam Cell" <exam@kvu-verify-now.example>
Reply-To: helper.desk@gmail.com
Subject: Re-validate
Date: Tue, 10 Nov 2026 13:02:00 +0000

Dear Student, re-validate within 24 hours: https://kvu-verify-now.example/login
"""

EMAIL_FULL_HEADERS = """Received: from relay.example (unknown [198.51.100.2]) by mx.example; Tue, 10 Nov 2026 13:02:05 +0000
Authentication-Results: mx.example; spf=fail; dkim=none; dmarc=fail
From: "KVU Exam Cell" <exam@kvu-verify-now.example>
Subject: Re-validate

Full headers.
"""


def test_contradictions_and_missing_evidence_lifecycle(client):
    client.post("/api/references", json={"name": "Kestrel Valley University", "aliases": ["KVU"], "official_domains": ["kvu.example"]}, headers=H)
    res = submit(client, EMAIL_NO_HEADERS, title="Email", source_type="email", claimed_org="Kestrel Valley University", observed_at="2026-11-10T14:00:00")
    iid = res["incident_id"]
    cons = client.get(f"/api/contradictions?incident_id={iid}").json()
    assert {"inconsistent_identity"} <= {c["type"] for c in cons}
    assert all(c["claim_a"]["text"] and c["claim_b"]["text"] for c in cons)
    gaps = client.get(f"/api/gaps?incident_id={iid}").json()
    hdr = next(g for g in gaps if g["title"].startswith("Full original email headers"))
    assert hdr["status"] == "open" and hdr["next_safe_step"] and hdr["why_it_matters"]
    before = client.get(f"/api/incidents/{iid}").json()["completeness_score"]
    r = client.post(f"/api/incidents/{iid}/evidence", files=[("files", ("headers.eml", EMAIL_FULL_HEADERS.encode(), "message/rfc822"))], headers=H)
    assert r.status_code == 200, r.text
    after = client.get(f"/api/incidents/{iid}").json()
    assert after["completeness_score"] > before
    assert client.get(f"/api/gaps?incident_id={iid}&status=resolved").json()
    assert len(after["confidence_history"]) >= 1
    c = cons[0]
    assert client.post("/api/reviews", json={"target_type": "contradiction", "target_id": c["id"], "decision": "resolved", "reasoning": "Mailing vendor"}, headers=H).status_code == 200
    assert client.get(f"/api/contradictions?incident_id={iid}").json()


def test_image_evidence_ocr_and_sanitized_file(client):
    img = Image.new("RGB", (400, 200), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    res = submit(client, "", files=[("files", ("shot.png", buf.getvalue(), "image/png"))], title="Image", source_type="screenshot", description="blank screenshot")
    ev = res["incident"]["evidence"][0]
    assert ev["kind"] in ("image", "qr") and ev["perceptual_hash"]
    f = client.get(f"/api/evidence/{ev['id']}/file")
    assert f.status_code == 200 and f.headers["content-type"] == "image/png"
    assert client.get("/api/evidence/EV-9999/file").status_code == 404


def test_timeline_snapshot_and_replay(client):
    a = submit(client, PHISH, title="A", observed_at="2026-11-10T08:00:00")
    inv = a["investigation_id"]
    evs = client.get(f"/api/timeline?investigation_id={inv}").json()["events"]
    assert evs and evs == sorted(evs, key=lambda e: e["at"])
    rep = client.get(f"/api/replay/{inv}").json()
    assert rep["frames"] and rep["frames"][-1]["state"]["incidents"] == 1
    early = client.get(f"/api/timeline/snapshot?investigation_id={inv}&at=2000-01-01T00:00:00").json()
    assert early["known"]["incidents"] == [] and early["discovered_later"]["incidents"]


def test_report_generation_html_pdf_and_xss_escaping(client):
    res = submit(client, PHISH, title="<script>alert(1)</script>", observed_at="2026-11-10T08:00:00")
    rid = client.post("/api/reports", json={"investigation_id": res["investigation_id"]}, headers=H).json()["id"]
    rep = client.get(f"/api/reports/{rid}").json()
    assert len(rep["content"]["sections"]) == 22
    html = client.get(f"/api/reports/{rid}/html").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    pdf = client.get(f"/api/reports/{rid}/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"


def test_assistant_grounded_and_ai_fallback(client):
    a = submit(client, PHISH, title="A")["incident_id"]
    b = submit(client, "Re-validate at https://kvu-verify-now.example/portal", title="B")["incident_id"]
    r = client.post("/api/assistant", json={"question": f"Why is {a} connected to {b}?"}, headers=H).json()
    assert r["grounding"] == "deterministic" and any(x["type"] == "relationship" for x in r["refs"])
    r = client.post("/api/assistant", json={"question": "Why is INC-0001 connected to INC-0099?"}, headers=H).json()
    assert "no record" in r["answer"].lower()
    r = client.post("/api/assistant", json={"question": "Write me a poem about clouds"}, headers=H).json()
    assert r["grounding"] == "none" and "unavailable" in r["answer"]


def test_llm_rejects_answers_citing_unknown_ids(monkeypatch):
    from app import config
    from app.engine import llm
    monkeypatch.setattr(config, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(config, "LLM_API_KEY", "test")
    monkeypatch.setattr(llm, "_call", lambda prompt: '{"answer": "INC-0042 is linked to INC-0001", "refs": ["INC-0001"]}')
    assert llm.answer("q", {}, {"INC-0001"}) is None
    monkeypatch.setattr(llm, "_call", lambda prompt: None)  # provider failure → nothing fabricated
    assert llm.interpret({}, "text") is None


def test_csrf_header_required_and_404s(client):
    assert client.post("/api/demo/reset").status_code == 403
    assert client.get("/api/incidents/INC-9999").status_code == 404
    assert client.get("/api/investigations/INV-9999").status_code == 404
    assert client.get("/api/reports/RPT-9999/pdf").status_code == 404
    assert client.patch("/api/settings", json={"values": {"evil": 1}}, headers=H).status_code == 400


def test_rate_limit_on_community(client):
    codes = [client.post("/api/community", json={"text": f"Suspicious SMS number {n} about parcel fee link"}, headers=H).status_code for n in range(14)]
    assert 429 in codes


def test_community_privacy_duplicates_deletion(client):
    r1 = client.post("/api/community", json={"text": "Call from +44 7700 900461 claiming hostel warden asked for student ID", "mode": "anonymous"}, headers=H).json()
    assert "900461" not in r1["masked_text"] and r1["deletion_token"]
    r2 = client.post("/api/community", json={"text": "Call from +44 7700 900461 claiming hostel warden asked for student ID!", "mode": "anonymous"}, headers=H).json()
    assert r2["status"] == "duplicate" and r2["duplicate_of"] == r1["id"]
    listing = client.get("/api/community").json()
    assert all("deletion_token" not in x and "deletion_token_hash" not in x for x in listing)
    assert client.post(f"/api/community/{r1['id']}/delete", json={"token": "wrong"}, headers=H).status_code == 400
    assert client.post(f"/api/community/{r1['id']}/delete", json={"token": r1["deletion_token"]}, headers=H).status_code == 200
    agg = client.get("/api/community/aggregate").json()
    assert agg["k_threshold"] >= 2


def test_sample_load_and_reset_preserves_user_data(client):
    mine = submit(client, PHISH, title="mine")["incident_id"]
    res = client.post("/api/demo/load", headers=H).json()
    assert len(res["incident_ids"]) == 10
    ov = client.get("/api/overview").json()
    assert ov["demo"] is True and ov["intelligence"]["total_incidents"] == 11
    assert client.get("/api/hypotheses?kind=campaign").json()
    assert client.get("/api/reports").json()
    client.post("/api/demo/reset", headers=H)
    left = client.get("/api/incidents").json()["items"]
    assert [i["id"] for i in left] == [mine]


def test_playground_is_ephemeral(client):
    r = client.post("/api/playground/analyze", json={"text": PHISH}, headers=H).json()
    assert r["category"] == "credential_phishing"
    c = client.post("/api/playground/compare", json={"a": PHISH, "b": "Your parcel is held, pay a fee at https://parcel-x.example"}, headers=H).json()
    assert c["assessment"]["assessment"] in ("weak_possible", "insufficient_information", "unresolved")
    assert client.get("/api/incidents").json()["total"] == 0


def test_impact_is_hypothetical(client):
    iid = submit(client, PHISH, title="A")["incident_id"]
    r = client.post("/api/impact", json={"incident_id": iid, "assumptions": {"audience": "students", "audience_size": 2000}}, headers=H).json()
    assert r["scenarios"] and all("hypothetical" in s["status"] for s in r["scenarios"])
    assert "assumption" in r["scenarios"][0]["exposure"]["statement"]


def test_mutation_and_dna_matrix(client):
    a = submit(client, PHISH, title="A", observed_at="2026-11-10T08:00:00")["incident_id"]
    b = submit(client, "KVU सूचना: आपका खाता 24 घंटे में बंद कर दिया जाएगा। तुरंत सत्यापन करें: hxxps://kvu-verify-now[.]example/hi", title="B", observed_at="2026-11-11T08:00:00")["incident_id"]
    m = client.get(f"/api/mutation?ids={a},{b}").json()
    lang = next(r for r in m["matrix"] if r["attribute"] == "Language")
    assert lang["status"] == "changed"
    assert m["steps"][0]["relationship"]
    mx = client.get(f"/api/dna-matrix?ids={a},{b}").json()
    assert mx["matrix"][0][0]["self"] and mx["matrix"][0][1]["relationship"]
