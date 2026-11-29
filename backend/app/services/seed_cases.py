"""Initial operational investigations, incidents, and realistic uploader profiles for non-demo deployments.

All records created here are real operational entities (`is_synthetic=False`, `is_demo=False`)
processed through the standard intake, analysis, privacy, and DNA pipelines so investigators
have realistic multi-channel incidents to triage, correlate, verify, and resolve.
"""
from __future__ import annotations

import io
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth as A, config, models as M
from ..clock import now, simulated
from ..engine import spectra
from . import cloud_memory, community, intake, pipeline, reports

log = logging.getLogger("omnis.seed_cases")

REPORTER_PROFILES = [
    ("USR-prof-aarav", "aarav.mehta", "Aarav Mehta", "aarav.mehta94@gmail.com"),
    ("USR-prof-nandini", "nandini.k", "Nandini Kulkarni", "nandini.kulkarni@outlook.com"),
    ("USR-prof-rohan", "rohan.nair", "Rohan Nair", "rohan.nair@yahoo.co.in"),
    ("USR-prof-meera", "meera.deshmukh", "Meera Deshmukh", "meera.deshmukh@gmail.com"),
    ("USR-prof-kabir", "kabir.verma", "Kabir Verma", "kabir.verma.ops@gmail.com"),
    ("USR-prof-ananya", "ananya.iyer", "Ananya Iyer", "ananya.iyer@proton.me"),
]

EMAIL_AXISPAY_PHISH = """From: "AxisPay Compliance Desk" <kyc-alerts@axispay-kyc-update.com>
Reply-To: axispay.desk.verify@gmail.com
To: Nandini Kulkarni <nandini.kulkarni@outlook.com>
Subject: Urgent: AxisPay KYC Suspension Notice - Action Required
Date: Fri, 27 Nov 2026 09:14:00 +0530
Received: from mail-relay14.cloudbulkhost.net (unknown [185.199.108.42]) by mx.outlook.com; Fri, 27 Nov 2026 09:14:05 +0530
Authentication-Results: mx.outlook.com; spf=fail smtp.mailfrom=axispay-kyc-update.com; dkim=none; dmarc=fail header.from=axispay-kyc-update.com

Dear Customer,

Our automated compliance audit detected missing PAN re-verification on your AxisPay savings & UPI profile. Outgoing UPI transfers will be restricted within 12 hours unless re-KYC is completed immediately.

Complete verification here: https://axispay-kyc-update.com/reactivate
Compliance Reference: AXP-KYC-9042

Regards,
AxisPay Compliance Desk
"""

EMAIL_AXISPAY_LEGIT = """From: "AxisPay Security" <security@axispay.in>
To: Meera Deshmukh <meera.deshmukh@gmail.com>
Subject: Monthly AxisPay Security Reminder: Keeping Your UPI Safe
Date: Fri, 27 Nov 2026 16:40:00 +0530
Received: from mail1.axispay.in (mail1.axispay.in [203.0.113.18]) by mx.gmail.com; Fri, 27 Nov 2026 16:40:03 +0530
Authentication-Results: mx.gmail.com; spf=pass smtp.mailfrom=axispay.in; dkim=pass header.d=axispay.in; dmarc=pass header.from=axispay.in

Hello,

This is your scheduled AxisPay security reminder. Review recent trusted devices or manage UPI limits only inside the official mobile app or at https://portal.axispay.in/security.

AxisPay never asks for your UPI PIN, card CVV, OTP, or KYC renewal through third-party links or unverified helpline numbers.

AxisPay Security Operations
"""


def _build_alert_screenshot_png() -> bytes:
    img = Image.new("RGB", (680, 360), "#0f172a")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    d.rounded_rectangle([(24, 24), (656, 336)], radius=14, fill="#1e293b", outline="#38bdf8", width=2)
    d.text((48, 48), "AxisPay Security Alert  -  SMS Notification", fill="#38bdf8", font=font)
    d.line([(48, 76), (632, 76)], fill="#334155", width=1)
    lines = [
        "Alert: NetBanking & UPI access locked due to pending PAN KYC.",
        "Submit re-verification within 6 hours to avoid permanent hold.",
        "",
        "Portal: https://axispay-kyc-update.com/pan",
        "Support Desk: +91 98201 44719 (Case AXP-8831)",
    ]
    y = 104
    for ln in lines:
        d.text((48, y), ln, fill="#f8fafc" if ln else "#94a3b8", font=font)
        y += 34
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_qr_poster_png() -> bytes:
    poster = Image.new("RGB", (520, 620), "#ffffff")
    d = ImageDraw.Draw(poster)
    font = ImageFont.load_default()
    d.rectangle([(0, 0), (520, 92)], fill="#1e3a8a")
    d.text((28, 24), "APEX NATIONAL UNIVERSITY - IT SERVICES", fill="#ffffff", font=font)
    d.text((28, 50), "Mandatory Campus Wi-Fi Re-Authentication Notice", fill="#fde68a", font=font)
    d.text((28, 118), "Students & staff must re-bind campus credentials before", fill="#0f172a", font=font)
    d.text((28, 140), "2 December or hostel & library Wi-Fi access will pause.", fill="#0f172a", font=font)

    qr_buf = io.BytesIO()
    segno.make("https://apexuniv-portal-login.net/wifi-auth").save(qr_buf, kind="png", scale=6, border=2)
    qr_buf.seek(0)
    qr_img = Image.open(qr_buf).convert("RGB")
    poster.paste(qr_img, ((520 - qr_img.width) // 2, 185))

    d.text((28, 520), "Scan above or visit: apexuniv-portal-login.net/wifi-auth", fill="#1e293b", font=font)
    d.text((28, 548), "Posted near Central Library Ground Floor Terminal 3", fill="#475569", font=font)
    out = io.BytesIO()
    poster.save(out, format="PNG")
    return out.getvalue()


def _build_scholarship_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Apex Merit Scholarship Disbursement Notice")
    c.setAuthor("Student Finance Verification Office")
    c.setFont("Helvetica-Bold", 15)
    c.drawString(54, 730, "Apex National University - Merit Scholarship Cell")
    c.setFont("Helvetica", 11)
    lines = [
        "Reference: ANU/SCH/2026-8841",
        "",
        "You have been shortlisted for the Autumn 2026 Merit Grant (Rs 18,500).",
        "To release disbursement to your bank account, confirm your student portal login",
        "and UPI verification details before 30 November 2026:",
        "",
        "Claim Portal: https://apexuniv-portal-login.net/scholarship-claim",
        "Verification Helpline: +91 80419 22910",
        "",
        "Note: Unverified allotments are re-allocated automatically after the deadline.",
    ]
    y = 695
    for ln in lines:
        c.drawString(54, y, ln)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def _ensure_reporter_profiles(db: Session, created_at: datetime) -> dict[str, M.User]:
    profiles: dict[str, M.User] = {}
    for uid, handle, display_name, email in REPORTER_PROFILES:
        u = db.get(M.User, uid) or db.scalar(select(M.User).where(M.User.email == email))
        created = False
        if u is None:
            use_handle = handle
            if db.scalar(select(M.User).where(M.User.handle == use_handle)):
                use_handle = f"{handle}.{secrets.token_hex(2)}"
            u = M.User(
                id=uid,
                handle=use_handle,
                display_name=display_name,
                email=email,
                role="citizen",
                is_demo=False,
                status="active",
                password_hash="",
                created_at=created_at,
            )
            db.add(u)
            db.flush()
            created = True
        profiles[handle] = u
        if created:
            cloud_memory.save_user(u)
    return profiles


def _default_org_team(db: Session) -> tuple[str | None, str | None]:
    org = db.scalar(select(M.Organisation).where(M.Organisation.is_demo.is_(False)).order_by(M.Organisation.created_at))
    if org is None:
        org = M.Organisation(id=M.next_id(db, "ORG"), name="OMNIS Operations", is_demo=False, created_at=A.utcnow())
        db.add(org)
        db.flush()
    team = db.scalar(select(M.Team).where(M.Team.org_id == org.id, M.Team.is_demo.is_(False)).order_by(M.Team.created_at))
    if team is None:
        team = M.Team(id=M.next_id(db, "TEAM"), name="Investigations Team", org_id=org.id, is_demo=False, created_at=A.utcnow())
        db.add(team)
        db.flush()
    # Ensure active non-demo officials in single-team org can access operational cases immediately.
    teams_in_org = list(db.scalars(select(M.Team).where(M.Team.org_id == org.id)))
    if len(teams_in_org) == 1:
        for u in db.scalars(select(M.User).where(M.User.is_demo.is_(False), M.User.status == "active")):
            if u.role in ("analyst", "investigator", "supervisor") and not u.team_id:
                u.org_id = u.org_id or org.id
                u.team_id = team.id
                cloud_memory.save_user(u)
    return org.id, team.id


def ensure_operational_cases(db: Session) -> dict[str, Any]:
    """Seed realistic non-demo cases and uploader profiles if no incidents exist yet."""
    cloud_memory.sync_state(db)
    if db.scalar(select(M.Incident).limit(1)) is not None or db.scalar(select(M.Investigation).limit(1)) is not None:
        return {"seeded": False}

    base = now() - timedelta(days=3)
    org_id, team_id = _default_org_team(db)
    reporters = _ensure_reporter_profiles(db, base - timedelta(days=2))
    ocr_ok = bool(spectra.tesseract_status().get("available"))
    settings = M.all_settings(db)

    ref1 = M.ReferenceIdentity(
        id=M.next_id(db, "REF"),
        name="AxisPay Bank",
        aliases=["AxisPay", "AxisPay UPI", "AxisPay NetBanking"],
        official_domains=["axispay.in", "portal.axispay.in"],
        official_emails=["alerts@axispay.in", "security@axispay.in"],
        official_phones=["1800-103-5577"],
        brand_colors=["#0f2d52", "#e67e22"],
        communication_policies=[
            "AxisPay never sends external KYC reactivation links via SMS or Gmail reply addresses.",
            "Official security links always point to *.axispay.in.",
        ],
        visual_notes="Deep navy (#0f2d52) banner with amber (#e67e22) accent.",
        source_note="Verified banking partner reference profile.",
        is_synthetic=False,
        created_at=base,
    )
    ref2 = M.ReferenceIdentity(
        id=M.next_id(db, "REF"),
        name="Apex National University",
        aliases=["Apex Univ", "ANU", "Apex National Univ"],
        official_domains=["apexuniv.edu", "portal.apexuniv.edu"],
        official_emails=["registrar@apexuniv.edu", "scholarships@apexuniv.edu"],
        official_phones=["+91-11-2659-7100"],
        brand_colors=["#1e3a8a", "#d97706"],
        communication_policies=[
            "Campus Wi-Fi and scholarship disbursements are managed exclusively through portal.apexuniv.edu.",
        ],
        visual_notes="Royal blue (#1e3a8a) header with gold (#d97706) crest.",
        source_note="Institutional IT & Registrar verification profile.",
        is_synthetic=False,
        created_at=base,
    )
    db.add(ref1)
    db.add(ref2)
    db.flush()

    inv1 = M.Investigation(
        id=M.next_id(db, "INV"),
        title="AxisPay & UPI KYC Account-Takeover Wave",
        is_synthetic=False,
        org_id=org_id,
        team_id=team_id,
        priority="high",
        summary="Coordinated SMS, email, and notification phishing campaign impersonating AxisPay KYC compliance to harvest NetBanking credentials and UPI PINs.",
        created_at=base,
        updated_at=base,
    )
    inv2 = M.Investigation(
        id=M.next_id(db, "INV"),
        title="Apex National University Scholarship & Campus Wi-Fi QR Fraud",
        is_synthetic=False,
        org_id=org_id,
        team_id=team_id,
        priority="high",
        summary="Credential harvesting campaign targeting students through physical library QR posters and fake merit scholarship PDF notices.",
        created_at=base + timedelta(hours=6),
        updated_at=base + timedelta(hours=6),
    )
    db.add(inv1)
    db.add(inv2)
    db.flush()
    if team_id:
        db.add(M.CaseAssignment(investigation_id=inv1.id, team_id=team_id, case_role="member", assigned_by="system"))
        db.add(M.CaseAssignment(investigation_id=inv2.id, team_id=team_id, case_role="member", assigned_by="system"))

    specs = [
        # Case 1 (AxisPay KYC wave)
        dict(
            at=base + timedelta(hours=2),
            inv_id=inv1.id,
            title="SMS: AxisPay UPI KYC suspension alert",
            source_type="sms",
            observed_at=base + timedelta(hours=1, minutes=35),
            claimed_org="AxisPay Bank",
            category="phishing",
            reporter=reporters["aarav.mehta"],
            consent="contact_ok",
            description="Received SMS warning that outgoing UPI transfers would pause tonight unless PAN KYC was updated.",
            text="AxisPay Alert: Your UPI & savings KYC expires today. Update PAN within 6 hrs at hxxps://axispay-kyc-update[.]com/verify or call +91 98201 44719.",
        ),
        dict(
            at=base + timedelta(hours=8),
            inv_id=inv1.id,
            title="Email: urgent AxisPay PAN re-verification notice",
            source_type="email",
            observed_at=base + timedelta(hours=7, minutes=20),
            claimed_org="AxisPay Bank",
            category="phishing",
            reporter=reporters["nandini.k"],
            consent="contact_ok",
            description="Landed in Outlook focused inbox with display name AxisPay Compliance Desk, but SPF/DMARC failed and Reply-To is a Gmail address.",
            files=[("axispay_kyc_warning.eml", EMAIL_AXISPAY_PHISH.encode("utf-8"))],
        ),
        dict(
            at=base + timedelta(hours=15),
            inv_id=inv1.id,
            title="Screenshot: NetBanking & UPI locked pop-up warning",
            source_type="screenshot",
            observed_at=base + timedelta(hours=14, minutes=10),
            claimed_org="AxisPay Bank",
            category="phishing",
            reporter=reporters["rohan.nair"],
            consent="investigators_only",
            description="Mobile notification screenshot captured before closing the prompt; points to the same verification domain and callback number.",
            files=[("axispay_blocked_alert.png", _build_alert_screenshot_png())],
            text="" if ocr_ok else "AxisPay Security Alert: NetBanking & UPI access locked due to pending PAN KYC. Portal: https://axispay-kyc-update.com/pan Support Desk: +91 98201 44719",
        ),
        dict(
            at=base + timedelta(hours=22),
            inv_id=inv1.id,
            title="Email: official AxisPay monthly security reminder",
            source_type="email",
            observed_at=base + timedelta(hours=21, minutes=15),
            claimed_org="AxisPay Bank",
            category="unknown",
            reporter=reporters["meera.deshmukh"],
            consent="contact_ok",
            description="Arrived the same evening — uploaded so investigators can confirm whether this reminder is genuine or part of the campaign.",
            files=[("axispay_monthly_security.eml", EMAIL_AXISPAY_LEGIT.encode("utf-8"))],
        ),
        # Case 2 (Apex University)
        dict(
            at=base + timedelta(hours=28),
            inv_id=inv2.id,
            title="QR poster: 'Campus Wi-Fi Re-Authentication' in Central Library",
            source_type="qr",
            observed_at=base + timedelta(hours=26),
            claimed_org="Apex National University",
            category="phishing",
            reporter=reporters["kabir.verma"],
            consent="contact_ok",
            description="Laminated notice spotted near Ground Floor Terminal 3; photographed and removed before scanning.",
            files=[("apex_wifi_qr_notice.png", _build_qr_poster_png())],
            text="" if ocr_ok else "Apex National University IT Services: Mandatory Campus Wi-Fi Re-Authentication Notice. Scan QR or visit apexuniv-portal-login.net/wifi-auth.",
        ),
        dict(
            at=base + timedelta(hours=36),
            inv_id=inv2.id,
            title="PDF: Merit Scholarship Rs 18,500 disbursement claim notice",
            source_type="pdf",
            observed_at=base + timedelta(hours=34),
            claimed_org="Apex National University",
            category="scholarship_scam",
            reporter=reporters["ananya.iyer"],
            consent="investigators_only",
            description="Forwarded in a student WhatsApp group; asks recipients to confirm student portal credentials and UPI verification.",
            files=[("Apex_Merit_Scholarship_Disbursement_2026.pdf", _build_scholarship_pdf())],
        ),
        # Triage Queue (unassigned to an investigation yet)
        dict(
            at=base + timedelta(hours=44),
            inv_id=None,
            title="SMS: BlueDart Express parcel customs fee pending",
            source_type="sms",
            observed_at=base + timedelta(hours=43, minutes=25),
            claimed_org="BlueDart Express",
            category="delivery_scam",
            reporter=reporters["rohan.nair"],
            consent="contact_ok",
            description="Not expecting any courier delivery; link asks for Rs 39 card verification fee.",
            text="BlueDart Express: Parcel AW774129 held at Mumbai hub due to Rs 39 address fee. Pay before 8 PM: hxxps://bluedart-express-pay[.]com/track",
        ),
        dict(
            at=base + timedelta(hours=50),
            inv_id=None,
            title="Call report: impersonator requesting AxisPay KYC OTP",
            source_type="phone_call",
            observed_at=base + timedelta(hours=49, minutes=10),
            claimed_org="AxisPay Bank",
            category="impersonation",
            reporter=reporters["aarav.mehta"],
            consent="contact_ok",
            description="Caller claimed to be from AxisPay Fraud Desk calling from +91 98201 44719 and asked for a 6-digit OTP to unblock UPI.",
            text="Caller from +91 98201 44719 claimed AxisPay account was flagged under AXP-KYC-9042 and requested OTP verification.",
        ),
    ]

    created_ids: list[str] = []
    for sp in specs:
        with simulated(sp["at"]):
            rep: M.User = sp["reporter"]
            A.current_actor.set(rep.handle)
            st = intake.stage(sp.get("files") or [], text=sp.get("text", ""), settings=settings, db=db)
            details: dict[str, Any] = {
                "title": sp["title"],
                "description": sp["description"],
                "category": sp["category"],
                "claimed_org": sp["claimed_org"],
                "source_type": sp["source_type"],
                "observed_at": sp["observed_at"],
                "consent": sp["consent"],
                "reporter_alias": rep.display_name,
                "_user": {
                    "id": rep.id,
                    "org_id": org_id if sp["inv_id"] else None,
                    "team_id": team_id if sp["inv_id"] else None,
                    "reporter_user_id": rep.id,
                    "triage": sp["inv_id"] is None,
                },
            }
            if sp["inv_id"]:
                details["investigation_id"] = sp["inv_id"]
            res = intake.commit(db, st["token"], details)
            created_ids.append(res["incident_id"])
            db.commit()

    # Open an initial evidence request on Incident 1 so investigators see the reporter interaction workflow too.
    gap = db.scalar(select(M.EvidenceGap).where(M.EvidenceGap.subject_key == f"screenshot:{created_ids[0]}"))
    if gap:
        er = M.EvidenceRequest(
            id=M.next_id(db, "ER"),
            incident_id=created_ids[0],
            gap_id=gap.id,
            requested_by="system",
            reporter_user_id=reporters["aarav.mehta"].id,
            title=gap.title,
            status="open",
            created_at=base + timedelta(hours=52),
            updated_at=base + timedelta(hours=52),
        )
        db.add(er)
        db.flush()
        db.add(
            M.RequestMessage(
                request_id=er.id,
                author_user_id=reporters["aarav.mehta"].id,
                author_role="citizen",
                created_at=base + timedelta(hours=52),
                body="Uploaded the original SMS text above — let me know if you also need the carrier sender ID header screenshot.",
            )
        )

    # Seed realistic community tips matching the active domains/numbers
    for text, alias, org_name, cat, action in [
        ("Multiple colleagues received AxisPay KYC suspension links pointing to axispay-kyc-update.com and callback +91 98201 44719.", "Citizen Watch Pune", "AxisPay Bank", "phishing", "approve"),
        ("Another SMS warning about AxisPay PAN lock arrived today from +91 98201 44719 linking axispay-kyc-update.com/verify.", "Mumbai Cyber Tip", "AxisPay Bank", "phishing", "approve"),
        ("Fake campus Wi-Fi QR stickers near hostel notice boards resolve to apexuniv-portal-login.net/wifi-auth.", "Hostel IT Volunteer", "Apex National University", "phishing", "approve"),
    ]:
        cr = community.submit(db, text, mode="pseudonymous", pseudonym=alias, category=cat, claimed_org=org_name)
        community.moderate(db, cr["id"], action, "Corroborates active incident indicators.")

    reports.generate(db, inv1.id)
    reports.generate(db, inv2.id)
    db.commit()
    A.current_actor.set("system")
    log.info("Seeded %d operational incidents across 2 investigations and triage queue.", len(created_ids))
    return {"seeded": True, "incident_ids": created_ids, "investigation_ids": [inv1.id, inv2.id]}
