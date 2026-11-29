"""Sample investigation — entirely fictional, clearly labelled SYNTHETIC.

The sample is not a hardcoded fixture: each incident is submitted through the real intake and
analysis pipeline under a simulated clock, so its DNA, relationships, hypotheses, contradictions,
gaps and timeline are genuinely computed. The human-review steps are scripted (and labelled so).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M
from ..clock import simulated
from ..engine import spectra
from . import community, intake, pipeline, reports

ASSETS = Path(__file__).resolve().parent.parent / "sample_assets"
SAMPLE_INVESTIGATION_TITLE = "Student-targeted impersonation reports — November (SAMPLE)"

EMAIL_EXAM = """From: "KVU Examination Cell" <exam-cell@kvu-student-verify.example>
Reply-To: kvu.helpdesk.verify@gmail.com
To: Priya Sharma <priya.s.student@gmail.com>
Subject: Mandatory Account Re-validation - Examination Cell
Date: Tue, 10 Nov 2026 13:02:00 +0000

Dear Student,

As part of the examination registration audit, all student accounts must be re-validated within 24 hours. Accounts that are not re-validated will be suspended and you may lose your exam registration.

Re-validate your account now: https://kvu-student-verify.example/login

Ref: EXM-4471

Regards,
Examination Cell
Kestrel Valley University
"""

EMAIL_EXAM_HEADERS = """Received: from relay7.bulkmail-hosting.example (unknown [198.51.100.23]) by mx.kvu-mail.example; Tue, 10 Nov 2026 13:02:05 +0000
Authentication-Results: mx.kvu-mail.example; spf=fail smtp.mailfrom=kvu-student-verify.example; dkim=none; dmarc=fail header.from=kvu-student-verify.example
From: "KVU Examination Cell" <exam-cell@kvu-student-verify.example>
Reply-To: kvu.helpdesk.verify@gmail.com
Subject: Mandatory Account Re-validation - Examination Cell
Date: Tue, 10 Nov 2026 13:02:00 +0000

Full original headers exported by the recipient. Message body identical to the earlier submission.
"""

EMAIL_LEGIT = """From: "KVU Registrar" <registrar@kvu.example>
To: students-2026@kvu.example
Subject: Reminder: Exam registration closes on 20 November
Date: Thu, 12 Nov 2026 09:45:00 +0000
Received: from mail.kvu.example (mail.kvu.example [192.0.2.10]) by mx.kvu.example; Thu, 12 Nov 2026 09:45:02 +0000
Authentication-Results: mx.kvu.example; spf=pass smtp.mailfrom=kvu.example; dkim=pass header.d=kvu.example; dmarc=pass

Dear Student,

This is a reminder that exam registration closes on 20 November. Please log in through the official portal at https://portal.kvu.example to complete your registration.

KVU will never ask for your password by email or SMS. If you receive a message asking for your password, report it to the IT desk.

Office of the Registrar
Kestrel Valley University
"""

EMAIL_PAYNEXA = """From: "PayNexa Seguridad" <alertas@paynexa-verificacion.example>
To: cliente@correo.example
Subject: Su cuenta PayNexa ha sido suspendida
Date: Fri, 13 Nov 2026 19:48:00 +0000

Estimado cliente,

Su cuenta PayNexa ha sido suspendida temporalmente por actividad inusual. Verifique su identidad en las próximas 24 horas para evitar el cierre definitivo de la cuenta.

Verifique aquí: https://paynexa-verificacion.example/acceso

Equipo de Seguridad PayNexa
"""

BASE = datetime(2026, 11, 10, 8, 0)


def T(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 11, day, hh, mm)


def _ocr_available() -> bool:
    return bool(spectra.tesseract_status().get("available"))


INCIDENTS = [
    dict(at=T(10, 9, 5), title="SMS: KVU student portal suspension warning", source_type="sms", observed_at=T(10, 8, 40), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="student-reporter-01", description="Received by SMS from an unknown sender ID. Did not click the link.",
         text="KVU Alert: Your student portal access will be suspended within 24 hours. Verify your credentials now at hxxps://kvu-student-verify[.]example/login to avoid losing your exam registration. -KVU IT Services"),
    dict(at=T(10, 15, 30), title="Email: mandatory account re-validation (Examination Cell)", source_type="email", observed_at=T(10, 13, 10), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="student-reporter-02", description="Arrived in my university-linked Gmail inbox. Looked official but the reply address is a Gmail account.", text=EMAIL_EXAM),
    dict(at=T(11, 10, 20), title="Screenshot: 'Unusual sign-in detected' notification", source_type="screenshot", observed_at=T(11, 7, 55), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="student-reporter-03", description="Pop-up notification on my phone that looked like it came from the KVU Portal app.", file="kvu_signin_notification.png",
         fallback_text="KVU Portal • now. Unusual sign-in detected. Someone signed in to your student account from a new device. Confirm your identity within 12 hours to avoid account lock: kvu-secure-login.example/verify"),
    dict(at=T(12, 9, 0), title="SMS (Hindi): student portal account will be closed", source_type="sms", observed_at=T(11, 18, 30), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="student-reporter-04", description="Hindi-language SMS forwarded by a first-year student.",
         text="KVU सूचना: आपका छात्र पोर्टल खाता 24 घंटे में बंद कर दिया जाएगा। परीक्षा पंजीकरण बचाने के लिए तुरंत सत्यापन करें: hxxps://kvu-student-verify[.]example/hi/login"),
    dict(at=T(12, 11, 15), title="Email: exam registration reminder from the Registrar", source_type="email", observed_at=T(12, 10, 0), claimed_org="Kestrel Valley University", category="unknown",
         reporter_alias="student-reporter-05", description="Not sure if this is real — it arrived the same week as the scam messages.", text=EMAIL_LEGIT),
    dict(at=T(12, 17, 30), title="SMS: SwiftCrate parcel held for customs fee", source_type="sms", observed_at=T(12, 16, 45), claimed_org="SwiftCrate", category="delivery_scam",
         reporter_alias="staff-reporter-01", description="Staff member received this; not expecting any parcel.",
         text="SwiftCrate: Your parcel is on hold due to an unpaid customs fee of Rs 49. Pay within 24 hours to avoid return to sender: hxxps://swiftcrate-redelivery[.]example/pay"),
    dict(at=T(13, 14, 10), title="QR poster: 'Campus Wi-Fi Upgrade' in library block", source_type="qr", observed_at=T(13, 12, 0), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="library-staff", description="Printed poster taped near the library entrance. Photographed and removed. QR not scanned with a phone.", file="kvu_wifi_poster.png",
         fallback_text="Kestrel Valley University IT Services. Campus Wi-Fi Upgrade. All students must re-register their devices before 18 November or lose network access. Scan the code below and sign in with your student portal password."),
    dict(at=T(14, 8, 40), title="Email (Spanish): PayNexa account suspended", source_type="email", observed_at=T(13, 20, 0), claimed_org="PayNexa", category="phishing",
         reporter_alias="exchange-student", description="Exchange student received this in Spanish on a personal account.", text=EMAIL_PAYNEXA),
    dict(at=T(15, 16, 0), title="PDF: scholarship disbursement notice", source_type="pdf", observed_at=T(13, 9, 30), claimed_org="Kestrel Valley University", category="scholarship_scam",
         reporter_alias="student-reporter-06", description="PDF attachment I received on 13 Nov asking for bank details.", file="kvu_scholarship_notice.pdf"),
    dict(at=T(17, 9, 10), title="SMS (Hinglish): hostel allotment cancellation", source_type="sms", observed_at=T(16, 19, 20), claimed_org="Kestrel Valley University", category="phishing",
         reporter_alias="hostel-rep", description="Hostel resident says it arrived by email late evening and asked them to call a number.",
         text="KVU Hostel Office: Aapka hostel allotment aaj raat cancel ho jayega. Turant call karein +44 7700 900461 aur apna student ID confirm karein. - Warden Desk"),
]


def _settings(db: Session) -> dict:
    return M.all_settings(db)


TEAM_B_INCIDENT = dict(at=T(18, 11, 0), title="SMS: KVU hostel fee refund", source_type="sms", observed_at=T(18, 10, 0), claimed_org="Kestrel Valley University", category="phishing",
                       reporter_alias="team-b-walkin", description="Reported at Team B's help desk. Different topic, same link domain.",
                       text="KVU Accounts: You are eligible for a hostel fee refund of Rs 4,800. Claim before Friday at hxxps://kvu-student-verify[.]example/refund")


def _teams(db: Session, user: M.User | None) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    """(org, team A, team B, detective A, detective B) — demo teams when present, else the loading user's team."""
    from ..seed import demo_org_and_teams
    from .. import config
    if config.DEMO_ACCOUNTS:
        org, teams = demo_org_and_teams(db)
        da = db.scalar(select(M.User).where(M.User.handle == "detective.a"))
        dbb = db.scalar(select(M.User).where(M.User.handle == "detective.b"))
        return org.id, teams["A"].id, teams["B"].id, da.id if da else None, dbb.id if dbb else None
    return (user.org_id if user else None), (user.team_id if user else None), None, (user.id if user else None), None


def load(db: Session, user: M.User | None = None) -> dict:
    """Load the sample. Existing sample data is replaced; user-created data is untouched."""
    from ..auth import current_actor
    current_actor.set("sample-script")  # sample events are attributed to the script, not to the loading user
    remove(db)
    db.commit()
    ocr_ok = _ocr_available()
    org_id, team_a, team_b, det_a, det_b = _teams(db, user)
    citizen = db.scalar(select(M.User).where(M.User.handle == "citizen"))
    with pipeline.synthetic_mode():
        with simulated(BASE):
            ref = M.ReferenceIdentity(id=M.next_id(db, "REF"), name="Kestrel Valley University", aliases=["KVU", "Kestrel Valley Univ"],
                                      official_domains=["kvu.example", "portal.kvu.example"], official_emails=["registrar@kvu.example", "it-desk@kvu.example"],
                                      official_phones=[], brand_colors=["#1f3a5f", "#c8a951"],
                                      communication_policies=["KVU never asks for passwords or OTPs by email or SMS.", "Official notices link only to *.kvu.example."],
                                      visual_notes="Navy (#1f3a5f) and gold (#c8a951) palette; serif wordmark; notices signed by a named office.",
                                      source_note="SAMPLE: manually supplied reference data for a fictional university.", is_synthetic=True)
            db.add(ref)
            inv = M.Investigation(id=M.next_id(db, "INV"), title=SAMPLE_INVESTIGATION_TITLE, is_synthetic=True, org_id=org_id, team_id=team_a, owner_id=det_a, priority="high",
                                  summary="Synthetic investigation: ten reports received by a fictional university over one week. Some are related, some are not, and one is genuine.")
            db.add(inv)
            db.flush()
            if team_a:
                db.add(M.CaseAssignment(investigation_id=inv.id, team_id=team_a, case_role="member", assigned_by="sample"))
            if det_a:
                db.add(M.CaseAssignment(investigation_id=inv.id, user_id=det_a, case_role="lead", assigned_by="sample"))
            pipeline.event(db, "status_changed", f"Investigation {inv.id} opened (SAMPLE)", investigation_id=inv.id, description=inv.title,
                           why="Synthetic data — generated by running the real pipeline under a simulated clock.")
            db.commit()
        ids = []
        for spec in INCIDENTS:
            with simulated(spec["at"]):
                files = []
                text = spec.get("text", "")
                if spec.get("file"):
                    files = [(spec["file"], (ASSETS / spec["file"]).read_bytes())]
                    if not ocr_ok and spec.get("fallback_text") and not spec["file"].endswith(".pdf"):
                        text = "[Reporter-supplied transcription — OCR is unavailable on this system]\n" + spec["fallback_text"]
                st = intake.stage(files, text=text, settings=_settings(db))
                details = {k: spec.get(k) for k in ("title", "description", "category", "claimed_org", "source_type", "reporter_alias")}
                details["observed_at"] = spec["observed_at"]
                details["investigation_id"] = inv.id
                res = intake.commit(db, st["token"], details)
                ids.append(res["incident_id"])
                inc_row = db.get(M.Incident, res["incident_id"])
                inc_row.org_id = org_id
                if citizen and len(ids) in (1, 9):  # the demo citizen reported INC-0001 (contact OK) and the scholarship PDF (identity to investigators only)
                    inc_row.reporter_user_id, inc_row.consent = citizen.id, ("contact_ok" if len(ids) == 1 else "investigators_only")
                db.commit()
            # scripted analyst actions between submissions
            if spec["at"] == T(12, 9, 0):
                with simulated(T(12, 9, 30)):
                    st = intake.stage([("INC-0002-full-headers.eml", EMAIL_EXAM_HEADERS.encode())], settings=_settings(db))
                    intake.commit(db, st["token"], {}, incident_id=ids[1])
                    db.commit()
            if spec["at"] == T(14, 8, 40):
                with simulated(T(14, 10, 0)):
                    rel = db.scalar(select(M.Relationship).where(M.Relationship.source_id == ids[0], M.Relationship.target_id == ids[1]))
                    if rel:
                        pipeline.review(db, "relationship", rel.id, "accept", "Same domain appears in both messages and matches several student reports. Accepted for further investigation (SAMPLE analyst decision).", "sample-analyst")
                    db.commit()
        with simulated(T(16, 11, 0)):
            inferred = sorted([r for r in db.scalars(select(M.Relationship)) if r.nature == "inferred"], key=lambda r: r.confidence_score)
            if inferred:
                pipeline.review(db, "relationship", inferred[0].id, "reject",
                                "Different look-alike domain and delivery channel; similarity is template-level only. Rejected until infrastructure evidence links them (SAMPLE analyst decision).", "sample-analyst")
            if len(inferred) > 1:
                pipeline.review(db, "relationship", inferred[1].id, "unresolved", "Look-alike domains differ; registration data needed before deciding (SAMPLE analyst decision).", "sample-analyst")
            db.commit()
        with simulated(T(17, 9, 30)):
            gap = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"confirm:{ids[4]}"))
            if gap:
                pipeline.review(db, "gap", gap.id, "confirmed_sent", "Registrar's office confirmed by its published phone number that it sent this reminder (SAMPLE).", "sample-analyst")
            db.commit()
        with simulated(T(18, 14, 0)):
            con = db.scalar(select(M.Contradiction).where(M.Contradiction.subject_key.like(f"pdf-created:{ids[8]}%")))
            if con:
                pipeline.review(db, "contradiction", con.id, "under_review", "Asked the reporter whether the PDF was re-downloaded after 13 Nov (SAMPLE).", "sample-analyst")
            db.commit()
        inv_b_id = None
        with simulated(T(18, 11, 0)):
            inv_b = M.Investigation(id=M.next_id(db, "INV"), title="Hostel fee refund SMS — Team B (SAMPLE)", is_synthetic=True, org_id=org_id, team_id=team_b, owner_id=det_b,
                                    summary="Synthetic second case handled by another team. It shares one link domain with the main sample — used to demonstrate need-to-know redaction.")
            db.add(inv_b)
            db.flush()
            inv_b_id = inv_b.id
            if team_b:
                db.add(M.CaseAssignment(investigation_id=inv_b.id, team_id=team_b, case_role="member", assigned_by="sample"))
            spec = TEAM_B_INCIDENT
            st = intake.stage([], text=spec["text"], settings=_settings(db))
            details = {k: spec.get(k) for k in ("title", "description", "category", "claimed_org", "source_type", "reporter_alias")}
            details.update(observed_at=spec["observed_at"], investigation_id=inv_b.id)
            res_b = intake.commit(db, st["token"], details)
            db.get(M.Incident, res_b["incident_id"]).org_id = org_id
            db.commit()
        with simulated(T(18, 15, 0)):
            community.seed_sample(db, ids)
            db.commit()
        with simulated(T(18, 16, 0)):
            gap = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"screenshot:{ids[0]}"))
            if gap and citizen and det_a:
                er = M.EvidenceRequest(id=M.next_id(db, "ER"), incident_id=ids[0], gap_id=gap.id, requested_by=det_a, reporter_user_id=citizen.id,
                                       title=gap.title, status="open", created_at=T(18, 16, 0), updated_at=T(18, 16, 0))
                db.add(er)
                db.flush()
                db.add(M.RequestMessage(request_id=er.id, author_user_id=det_a, author_role="investigator", created_at=T(18, 16, 0),
                                        body="Hello — thank you for your report. Could you upload a screenshot of the SMS exactly as it appeared on your phone? Please crop out anything personal. (SAMPLE)"))
                pipeline.event(db, "evidence_gap_identified", f"Evidence requested from reporter ({er.id})", actor="ANALYST", investigation_id=inv.id, incident_id=ids[0],
                               description=gap.title, why="Investigators can ask the original reporter for missing evidence through the portal.")
                pipeline.notify(db, "An investigator asked for more information", f"About your report {ids[0]}", "info", "/my", user_id=citizen.id)
            db.commit()
        with simulated(T(19, 10, 0)):
            reports.generate(db, inv.id)
            db.commit()
    return {"investigation_id": inv.id, "incident_ids": ids, "ocr_available": ocr_ok, "team_b_investigation_id": inv_b_id}


def remove(db: Session) -> dict:
    """Delete only synthetic records, preserving anything the user created."""
    counts = {}
    sample_incs = [i.id for i in db.scalars(select(M.Incident).where(M.Incident.is_synthetic.is_(True)))]
    for model in (M.Relationship, M.Hypothesis, M.Contradiction, M.EvidenceGap, M.TimelineEvent, M.Report, M.CommunityReport, M.Review):
        rows = list(db.scalars(select(model).where(model.is_synthetic.is_(True))))
        counts[model.__tablename__] = len(rows)
        for r in rows:
            db.delete(r)
    for r in db.scalars(select(M.Relationship)):
        if r.source_id in sample_incs or r.target_id in sample_incs:
            db.delete(r)
    for model in (M.Hypothesis, M.Contradiction, M.EvidenceGap):
        for r in db.scalars(select(model)):
            if set(r.incident_ids or []) & set(sample_incs):
                db.delete(r)
    sample_invs = [v.id for v in db.scalars(select(M.Investigation).where(M.Investigation.is_synthetic.is_(True)))]
    for model, col in ((M.CaseAssignment, M.CaseAssignment.investigation_id), (M.AccessRequest, M.AccessRequest.investigation_id), (M.CaseShare, M.CaseShare.investigation_id)):
        for r in db.scalars(select(model).where(col.in_(sample_invs or ["-"]))):
            db.delete(r)
    for r in db.scalars(select(M.EvidenceRequest).where(M.EvidenceRequest.incident_id.in_(sample_incs or ["-"]))):
        for m in db.scalars(select(M.RequestMessage).where(M.RequestMessage.request_id == r.id)):
            db.delete(m)
        db.flush()
        db.delete(r)
    for model, col in ((M.CustodyEvent, M.CustodyEvent.incident_id),):
        for r in db.scalars(select(model).where(col.in_(sample_incs or ["-"]))):
            db.delete(r)
    for n_ in db.scalars(select(M.Notification).where(M.Notification.investigation_id.in_(sample_invs or ["-"]))):
        db.delete(n_)
    db.flush()
    for model in (M.Incident, M.ReferenceIdentity, M.Investigation):
        rows = list(db.scalars(select(model).where(model.is_synthetic.is_(True))))
        counts[model.__tablename__] = len(rows)
        for r in rows:
            db.delete(r)
    db.flush()
    from .. import config
    from . import cloud_memory
    import shutil
    for iid in sample_incs:
        shutil.rmtree(config.EVIDENCE_DIR / iid, ignore_errors=True)
        cloud_memory.delete_evidence_prefix(iid)
    M.set_setting(db, "nexus_suppressed", {k: v for k, v in (M.get_setting(db, "nexus_suppressed") or {}).items() if not any(i in k for i in sample_incs)})
    # reset sequential ids only for tables that are now empty (never for organisations/teams/users)
    for prefix, model in (("INC", M.Incident), ("EV", M.Evidence), ("REL", M.Relationship), ("HYP", M.Hypothesis), ("CON", M.Contradiction),
                          ("GAP", M.EvidenceGap), ("RPT", M.Report), ("INV", M.Investigation), ("CR", M.CommunityReport), ("REF", M.ReferenceIdentity),
                          ("ER", M.EvidenceRequest), ("AR", M.AccessRequest)):
        if not db.scalar(select(model).limit(1)) and (row := db.get(M.IdCounter, prefix)):
            db.delete(row)
    return counts
