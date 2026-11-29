"""Accounts, roles, need-to-know access, citizen portal, evidence requests, custody, two-person rule,
signed packages and case operations."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import DEMO_PW, H, login, submit
from app.main import app
from app import auth as A


def fresh(email=None, portal="official"):
    c = TestClient(app)
    if email:
        login(c, email, portal)
    return c


@pytest.fixture()
def loaded(client):
    r = client.post("/api/demo/load", headers=H).json()
    return client, r


# ---------------------------------------------------------------- Phase 1: auth
def test_unauthenticated_is_blocked_but_anonymous_reporting_works(anon):
    assert anon.get("/api/incidents").status_code == 401
    assert anon.get("/api/overview").status_code == 401
    st = anon.post("/api/intake/stage", data={"text": "Your parcel is held, pay Rs 49 at hxxps://parcel-fee-now[.]example"}, headers=H).json()
    r = anon.post("/api/intake/commit", json={"token": st["token"], "title": "Anonymous SMS", "source_type": "sms"}, headers=H).json()
    assert r["status"] == "received" and r["tracked"] is False and r["safety_guidance"] and "incident" not in r
    assert any("1930" in s for g in r["safety_guidance"] for s in g["steps"])


def test_portals_are_separate_and_wrong_password_locks(anon):
    r = anon.post("/api/auth/login", json={"email": "citizen@omnis.demo", "password": DEMO_PW, "portal": "official"}, headers=H)
    assert r.status_code == 403
    r = anon.post("/api/auth/login", json={"email": "detective.a@omnis.demo", "password": DEMO_PW, "portal": "citizen"}, headers=H)
    assert r.status_code == 403
    for _ in range(5):
        assert anon.post("/api/auth/login", json={"email": "analyst.a@omnis.demo", "password": "wrong", "portal": "official"}, headers=H).status_code == 401
    r = anon.post("/api/auth/login", json={"email": "analyst.a@omnis.demo", "password": DEMO_PW, "portal": "official"}, headers=H)
    assert r.status_code == 423


def test_official_registration_needs_approval_and_mfa(anon):
    r = anon.post("/api/auth/register-official", json={"email": "new.det@police.example", "password": "Str0ngPassword", "display_name": "New Detective",
                                                       "requested_role": "investigator", "organisation": "Cyber Cell"}, headers=H)
    assert r.json()["status"] == "pending"
    r = anon.post("/api/auth/login", json={"email": "new.det@police.example", "password": "Str0ngPassword", "portal": "official"}, headers=H)
    assert r.status_code == 403 and "approval" in r.json()["detail"]
    admin = fresh("admin@omnis.demo")
    uid = next(u["id"] for u in admin.get("/api/admin/users").json() if u["email"] == "new.det@police.example")
    assert admin.patch(f"/api/admin/users/{uid}", json={"status": "active", "team_id": "TEAM-0001"}, headers=H).status_code == 200
    r = anon.post("/api/auth/login", json={"email": "new.det@police.example", "password": "Str0ngPassword", "portal": "official"}, headers=H).json()
    assert r["mfa_enroll_required"] and r["otpauth_uri"].startswith("otpauth://totp/")
    assert anon.post("/api/auth/mfa", json={"challenge": r["challenge"], "code": "000000"}, headers=H).status_code == 401
    ok = anon.post("/api/auth/mfa", json={"challenge": r["challenge"], "code": A.totp_code(r["secret"])}, headers=H)
    assert ok.status_code == 200 and ok.json()["user"]["mfa_enabled"]
    assert anon.get("/api/auth/me").json()["user"]["role"] == "investigator"
    sessions = anon.get("/api/auth/sessions").json()
    assert any(s["current"] for s in sessions)
    anon.post(f"/api/auth/sessions/{sessions[0]['id']}/revoke", headers=H)
    assert anon.get("/api/auth/me").json()["user"] is None


def test_citizen_email_code_login(anon):
    r = anon.post("/api/auth/otp/request", json={"email": "someone@mail.example"}, headers=H).json()
    assert r["demo_code"]
    assert anon.post("/api/auth/otp/verify", json={"email": "someone@mail.example", "code": "999999" if r["demo_code"] != "999999" else "111111"}, headers=H).status_code == 401
    ok = anon.post("/api/auth/otp/verify", json={"email": "someone@mail.example", "code": r["demo_code"]}, headers=H)
    assert ok.status_code == 200 and ok.json()["user"]["role"] == "citizen"
    assert anon.get("/api/incidents").status_code == 403


def test_totp_matches_rfc6238_vector():
    # RFC 6238 test secret "12345678901234567890" at T=59 → 94287082 (8 digits); 6-digit truncation → 287082
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert A.totp_code(secret, 59, digits=8) == "94287082"
    assert A.verify_password("Abcdefgh12", A.hash_password("Abcdefgh12")) and not A.verify_password("x", A.hash_password("y"))


# ---------------------------------------------------------------- Phase 1: need-to-know
def test_team_b_cannot_see_team_a_case_and_sees_redacted_matches(loaded):
    client, r = loaded
    team_a_inv, team_b_inv = r["investigation_id"], r["team_b_investigation_id"]
    b = fresh("detective.b@omnis.demo")
    invs = [v["id"] for v in b.get("/api/investigations").json()]
    assert team_b_inv in invs and team_a_inv not in invs
    res = b.get("/api/incidents/INC-0001")
    assert res.status_code == 403 and res.json()["detail"]["restricted"] and res.json()["detail"]["investigation_id"] == team_a_inv
    g = b.get(f"/api/graph?investigation_id={team_b_inv}").json()
    ext = [n for n in g["nodes"] if n["type"] == "external"]
    assert ext and ext[0]["id"] == f"ext:{team_a_inv}"
    assert not [n for n in g["nodes"] if n["type"] == "incident" and n["id"] != "INC-0011"]
    blob = json.dumps(g)
    assert "INC-0001" not in blob and "INC-0002" not in blob
    s = b.get("/api/search?q=kvu-student").json()["results"]
    assert any(x["type"] == "restricted" and x["id"] == team_a_inv for x in s)
    assert not any(x["type"] == "incident" and x["id"] == "INC-0001" for x in s)
    a = b.post("/api/assistant", json={"question": "Why is INC-0001 connected to INC-0011?"}, headers=H).json()
    assert a["grounding"] == "access-control"
    # access request → supervisor of Team A approves → time-limited read access
    assert b.post("/api/access-requests", json={"investigation_id": team_a_inv, "reason": "short"}, headers=H).status_code == 422
    ar = b.post("/api/access-requests", json={"investigation_id": team_a_inv, "reason": "Same domain as my refund case INV-0002; need to compare infrastructure."}, headers=H).json()
    assert client.get("/api/access-requests").json()["to_decide"][0]["id"] == ar["id"]
    sup_b = fresh("supervisor.b@omnis.demo")
    assert sup_b.post(f"/api/access-requests/{ar['id']}/decide", json={"decision": "approve"}, headers=H).status_code == 403
    d = client.post(f"/api/access-requests/{ar['id']}/decide", json={"decision": "approve", "note": "OK for 72h"}, headers=H).json()
    assert d["status"] == "approved" and d["expires_at"]
    assert b.get("/api/incidents/INC-0001").status_code == 200
    assert b.patch("/api/incidents/INC-0001", json={"notes": "x"}, headers=H).status_code == 403  # grant is read-only


def test_admin_sees_no_case_content_and_auditor_is_read_only(loaded):
    admin = fresh("admin@omnis.demo")
    assert admin.get("/api/incidents").json()["total"] == 0
    aud = fresh("auditor@omnis.demo")
    assert aud.get("/api/incidents").json()["total"] >= 10
    assert aud.patch("/api/incidents/INC-0001", json={"notes": "x"}, headers=H).status_code == 403
    assert aud.get("/api/admin/audit").status_code == 200
    det = fresh("detective.a@omnis.demo")
    assert det.get("/api/admin/audit").status_code == 403 and det.get("/api/admin/users").status_code == 403


def test_events_and_reviews_record_the_real_user(loaded):
    client, r = loaded
    submit(client, "KVU: verify at https://kvu-verify-x.example/login within 24 hours", title="Mine")
    evs = client.get("/api/timeline").json()["events"]
    assert any(e.get("user_handle") == "supervisor.a" for e in evs if "Mine" in e["title"] or e["type"] == "incident_submitted")


# ---------------------------------------------------------------- Phase 2: citizen portal & evidence requests
def test_citizen_tracking_and_evidence_request_flow(loaded):
    client, r = loaded
    cit = fresh("citizen@omnis.demo", "citizen")
    mine = cit.get("/api/my/reports").json()["reports"]
    assert {m["reference"] for m in mine} >= {"INC-0001", "INC-0009"}
    m1 = next(m for m in mine if m["reference"] == "INC-0001")
    assert m1["stage"] == "Linked to a case" and "analysis" not in json.dumps(m1).lower().replace("analysis_completed", "")
    reqs = cit.get("/api/my/requests").json()
    assert reqs and reqs[0]["status"] == "open" and reqs[0]["messages"][0]["author"] == "Investigating officer"
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (300, 500), "white").save(buf, format="PNG")
    st = cit.post("/api/intake/stage", files=[("files", ("sms.png", buf.getvalue(), "image/png"))], headers=H).json()
    rep = cit.post(f"/api/my/requests/{reqs[0]['id']}/reply", json={"body": "Here is the screenshot.", "token": st["token"]}, headers=H).json()
    assert rep["status"] == "answered"
    inc = client.get("/api/incidents/INC-0001").json()
    assert len(inc["evidence"]) == 2 and inc["reporter"]["contactable"]
    gap = client.get("/api/gaps?incident_id=INC-0001&status=provided").json()
    assert any(g["title"].startswith("Screenshot of INC-0001") for g in gap)
    assert cit.get("/api/incidents/INC-0001").status_code == 403
    # consent gate: INC-0009's reporter allowed identity to investigators only — no contact
    assert client.post("/api/evidence-requests", json={"incident_id": "INC-0009", "message": "Please send the original email."}, headers=H).status_code == 400
    # identity withheld when consent is anonymous
    st = cit.post("/api/intake/stage", data={"text": "Got a weird KVU message asking for my OTP within 2 hours"}, headers=H).json()
    sub = cit.post("/api/intake/commit", json={"token": st["token"], "title": "OTP message", "source_type": "sms", "consent": "anonymous"}, headers=H).json()
    assert sub["tracked"]
    triage = client.get("/api/triage").json()
    t = next(x for x in triage if x["id"] == sub["incident_id"])
    assert t["consent"] == "anonymous"
    det = client.get(f"/api/incidents/{sub['incident_id']}").json()
    assert det["reporter"]["name"].startswith("Anonymous")
    # triage → case: citizen sees "Linked to a case"
    client.patch(f"/api/incidents/{sub['incident_id']}", json={"investigation_id": r["investigation_id"]}, headers=H)
    assert next(m for m in cit.get("/api/my/reports").json()["reports"] if m["reference"] == sub["incident_id"])["stage"] == "Linked to a case"


# ---------------------------------------------------------------- Phase 3: custody, two-person rule, package
def test_custody_two_person_rule_and_signed_package(loaded):
    client, r = loaded
    inc = client.get("/api/incidents/INC-0003").json()
    ev = next(x["id"] for x in inc["evidence"] if x["has_file"])
    f = client.get(f"/api/evidence/{ev}/file")
    assert f.headers["x-omnis-integrity"] == "ok"
    log = client.get("/api/incidents/INC-0003/custody").json()
    assert {"ingest", "view", "download"} <= {c["action"] for c in log}
    rel = next(x for x in client.get("/api/relationships").json() if x["nature"] == "observed" and x["source_id"].startswith("INC-") and x["target_id"].startswith("INC-"))
    first = client.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "verify", "reasoning": "Registry data matches"}, headers=H).json()
    assert first["status"] == "verification_requested"
    again = client.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "verify", "reasoning": "self"}, headers=H)
    assert again.status_code == 400 and "Two-person" in again.json()["detail"]
    analyst = fresh("analyst.a@omnis.demo")
    assert analyst.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "verify", "reasoning": "x"}, headers=H).status_code == 403
    det = fresh("detective.a@omnis.demo")
    done = det.post("/api/reviews", json={"target_type": "relationship", "target_id": rel["id"], "decision": "verify", "reasoning": "Confirmed independently"}, headers=H).json()
    assert done["status"] == "verified"
    hist = client.get(f"/api/relationships/{rel['id']}").json()["history"]
    assert "requested by supervisor.a, confirmed by detective.a" in hist[-1]["reason"]
    pkg = det.get(f"/api/investigations/{r['investigation_id']}/package")
    assert pkg.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(pkg.content))
    assert {"manifest.json", "signature.json", "custody_log.json", "review_history.json"} <= set(z.namelist())
    v = det.post("/api/packages/verify", files=[("file", ("p.zip", pkg.content, "application/zip"))], headers=H).json()
    assert v["verdict"] == "INTACT"
    # tamper with one evidence file
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as w:
        for n in z.namelist():
            data = z.read(n)
            if n.startswith("evidence/") and n.endswith(".txt"):
                data = data + b" tampered"
            w.writestr(n, data)
    v2 = det.post("/api/packages/verify", files=[("file", ("p.zip", out.getvalue(), "application/zip"))], headers=H).json()
    assert v2["verdict"] != "INTACT" and v2["problems"]


def test_case_assignment_and_cross_org_share(loaded):
    client, r = loaded
    admin = fresh("admin@omnis.demo")
    org2 = admin.post("/api/admin/orgs", json={"name": "Partner University CERT"}, headers=H).json()["id"]
    new = admin.post("/api/admin/users", json={"email": "cert@partner.example", "display_name": "Partner CERT", "role": "investigator", "org_id": org2}, headers=H).json()
    uid = new["user"]["id"]
    inv = r["investigation_id"]
    res = client.post(f"/api/investigations/{inv}/assignments", json={"user_id": uid}, headers=H)
    assert res.status_code == 403
    assert client.post(f"/api/investigations/{inv}/share", json={"org_id": org2, "note": "Joint review"}, headers=H).status_code == 200
    assert client.post(f"/api/investigations/{inv}/assignments", json={"user_id": uid, "case_role": "reviewer"}, headers=H).status_code == 200
    meta = client.get(f"/api/investigations/{inv}/case").json()
    assert any(a["user_id"] == uid for a in meta["assignments"]) and meta["shares"]


# ---------------------------------------------------------------- Phase 4
def test_stix_abuse_draft_rdap_fallback_and_watch(loaded, monkeypatch):
    client, r = loaded
    stix = client.get(f"/api/investigations/{r['investigation_id']}/stix").json()
    types = {o["type"] for o in stix["objects"]}
    assert stix["type"] == "bundle" and {"incident", "indicator", "relationship", "grouping", "identity"} <= types
    assert not any("phone" in o.get("pattern", "") for o in stix["objects"])
    d = client.get("/api/incidents/INC-0001/abuse-draft?domain=kvu-student-verify.example").json()
    assert "Draft only" in d["note"] and "kvu-student-verify[.]example" in d["body"] and "hxxp" in d["body"]
    assert client.post("/api/rdap", json={"incident_id": "INC-0001", "domain": "kvu-student-verify.example"}, headers=H).status_code == 400  # reserved TLD
    iid = submit(client, "Pay the fee at https://real-looking-domain.com/pay within 24 hours", title="RDAP test")["incident_id"]
    from app.api import ops_routes
    monkeypatch.setattr(ops_routes, "rdap_fetch", lambda d: (_ for _ in ()).throw(ConnectionError("offline")))
    assert client.post("/api/rdap", json={"incident_id": iid, "domain": "real-looking-domain.com"}, headers=H).status_code == 503
    monkeypatch.setattr(ops_routes, "rdap_fetch", lambda d: {"events": [{"eventAction": "registration", "eventDate": "2026-11-01T00:00:00Z"}],
                                                             "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar"]]]}], "status": ["active"]})
    ok = client.post("/api/rdap", json={"incident_id": iid, "domain": "real-looking-domain.com"}, headers=H).json()
    assert ok["registered"].startswith("2026-11-01") and ok["registrar"] == "Example Registrar"
    assert not [g for g in client.get(f"/api/gaps?incident_id={iid}&status=open").json() if g["title"].startswith("Registration date")]
    ind = next(i for i in client.get(f"/api/incidents/{iid}").json()["indicators"] if i["type"] == "domain")
    assert client.post("/api/watches", json={"indicator_id": ind["id"]}, headers=H).status_code == 200
    det = fresh("detective.a@omnis.demo")
    submit(det, "Second message: pay at https://real-looking-domain.com/fee", title="Watch trigger")
    notes = client.get("/api/notifications").json()["items"]
    assert any(n["title"].startswith("Watched indicator") for n in notes)


def test_cli_create_admin_requires_mfa_enrolment(anon):
    from app.cli import create_admin
    create_admin("cli.admin@agency.example", "CLI Admin", "Str0ngPassword!x")
    r = anon.post("/api/auth/login", json={"email": "cli.admin@agency.example", "password": "Str0ngPassword!x", "portal": "official"}, headers={"X-OMNIS-Client": "web"})
    assert r.status_code == 200 and r.json().get("mfa_enroll_required")
    with pytest.raises(SystemExit):
        create_admin("weak@agency.example", "Weak", "short")
