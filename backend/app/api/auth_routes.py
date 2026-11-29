"""Authentication & access-request endpoints: investigator portal (admin-approved, mandatory TOTP),
citizen portal (password or email one-time code), sessions, and need-to-know access requests."""
from __future__ import annotations

import logging
import re
import secrets
from datetime import timedelta
from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth as A, config, models as M
from ..access import Ctx, get_ctx, require_official, require_user
from ..db import get_db
from ..services import cloud_memory, mailer, pipeline

router = APIRouter(prefix="/api")
log = logging.getLogger("omnis.auth")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def _client(request: Request) -> tuple[str, str]:
    return (request.client.host if request.client else "local"), request.headers.get("user-agent", "")[:300]


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(config.SESSION_COOKIE, token, httponly=True, samesite="lax", secure=config.COOKIE_SECURE,
                    max_age=int(config.SESSION_HOURS * 3600), path="/")


def _start_session(db: Session, resp: Response, request: Request, u: M.User) -> dict[str, Any]:
    ip, ua = _client(request)
    token = A.create_session(db, u, ip, ua)
    u.last_login = A.utcnow()
    u.failed_logins = 0
    A.audit(db, "login_success", u.id, {"role": u.role}, actor=u.handle)
    db.commit()
    _set_cookie(resp, token)
    return {"user": A.user_public(u, db)}


def _fail(db: Session, u: M.User | None, why: str = "Invalid email or password.") -> None:
    if u is not None:
        u.failed_logins = (u.failed_logins or 0) + 1
        if u.failed_logins >= A.MAX_FAILED:
            u.locked_until = A.utcnow() + timedelta(minutes=A.LOCK_MINUTES)
            u.failed_logins = 0
            A.audit(db, "account_locked", u.id, {"minutes": A.LOCK_MINUTES}, actor=u.handle)
        A.audit(db, "login_failed", u.id, {}, actor=u.handle)
        db.commit()
    raise HTTPException(401, why)


def _check_locked(u: M.User) -> None:
    if u.locked_until and u.locked_until > A.utcnow():
        mins = int((u.locked_until - A.utcnow()).total_seconds() // 60) + 1
        raise HTTPException(423, f"Account locked after repeated failed attempts. Try again in {mins} minute(s).")


# ------------------------------------------------------------------ login
class LoginBody(BaseModel):
    email: str = Field(..., max_length=200)
    password: str = Field(..., max_length=200)
    portal: Literal["official", "citizen"] = "citizen"


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    u = db.scalar(select(M.User).where(M.User.email == body.email.strip().lower()))
    if u is None or not u.password_hash:
        A.verify_password(body.password, A.hash_password("timing-equaliser"))
        _fail(db, None)
    _check_locked(u)
    if not A.verify_password(body.password, u.password_hash):
        _fail(db, u)
    if u.status == "pending":
        raise HTTPException(403, "Your account is awaiting approval by an administrator.")
    if u.status == "rejected":
        raise HTTPException(403, "Your investigator account request was rejected by an administrator.")
    if u.status != "active":
        raise HTTPException(403, "This account is suspended. Contact your administrator.")
    if body.portal == "official" and u.role not in A.OFFICIAL_ROLES:
        raise HTTPException(403, "This is the investigator portal. Citizens sign in through the reporting portal.")
    if body.portal == "citizen" and u.role in A.OFFICIAL_ROLES:
        raise HTTPException(403, "Officials must sign in through the investigator portal.")
    if A.needs_mfa(u):
        ip, ua = _client(request)
        if not u.mfa_secret:
            u.mfa_secret = A.new_totp_secret()
        challenge = A.create_session(db, u, ip, ua, purpose="mfa_challenge", minutes=10)
        u.failed_logins = 0
        db.commit()
        cloud_memory.save_user(u)
        if u.mfa_enabled:
            return {"mfa_required": True, "challenge": challenge}
        return {"mfa_enroll_required": True, "challenge": challenge, "secret": u.mfa_secret, "otpauth_uri": A.otpauth_uri(u.mfa_secret, u.email)}
    return _start_session(db, response, request, u)


class MfaBody(BaseModel):
    challenge: str
    code: str = Field(..., max_length=12)


@router.post("/auth/mfa")
def mfa_verify(body: MfaBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    found = A.session_for(db, body.challenge, purpose="mfa_challenge")
    if not found:
        raise HTTPException(401, "Sign-in step expired. Please enter your password again.")
    chal, u = found
    _check_locked(u)
    if not A.verify_totp(u.mfa_secret, body.code):
        _fail(db, u, "Incorrect or expired authentication code.")
    enrolled_now = False
    if not u.mfa_enabled:
        u.mfa_enabled = True
        enrolled_now = True
        A.audit(db, "mfa_enrolled", u.id, {}, actor=u.handle)
    chal.revoked = True
    res = _start_session(db, response, request, u)
    if enrolled_now:
        cloud_memory.save_user(u)
    return res


@router.get("/auth/mfa/qr")
def mfa_qr(challenge: str, db: Session = Depends(get_db)) -> Response:
    cloud_memory.sync_state(db)
    found = A.session_for(db, challenge, purpose="mfa_challenge")
    if not found or found[1].mfa_enabled:
        raise HTTPException(404, "No enrolment in progress.")
    import io
    uri = A.otpauth_uri(found[1].mfa_secret, found[1].email)
    try:
        import segno
        buf = io.BytesIO()
        segno.make(uri).save(buf, kind="png", scale=7, border=2)
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception:
        try:
            import cv2
            import numpy as np  # noqa: F401
            from PIL import Image
            qr = cv2.QRCodeEncoder.create().encode(uri)
            img = Image.fromarray(cv2.resize(qr, (qr.shape[1] * 8, qr.shape[0] * 8), interpolation=cv2.INTER_NEAREST))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
        except Exception:
            raise HTTPException(404, "QR rendering unavailable — enter the secret manually.")


# ------------------------------------------------------------------ email one-time code (citizens)
class OtpRequest(BaseModel):
    email: str = Field(..., max_length=200)


@router.post("/auth/otp/request")
def otp_request(body: OtpRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    if not config.DEMO_ACCOUNTS and not mailer.configured():
        raise HTTPException(503, "Email service is not configured. Configure OMNIS_RESEND_API_KEY or OMNIS_SMTP_HOST to send verification codes.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.add(M.LoginCode(email=email, code_hash=A._hash(code), expires_at=A.utcnow() + timedelta(minutes=10)))
    db.commit()
    emailed = mailer.send_email(
        email,
        "Your OMNIS X sign-in code",
        f"Your OMNIS X one-time sign-in code is: {code}\n\nThis code expires in 10 minutes.",
    )
    if not emailed:
        if not config.DEMO_ACCOUNTS:
            raise HTTPException(503, "Could not send verification email. Check your email configuration.")
        log.warning("OMNIS X one-time sign-in code for %s: %s (valid 10 minutes)", email, code)
        print(f"[OMNIS X] One-time sign-in code for {email}: {code}", flush=True)
    note = (
        f"A 6-digit verification code was sent to {email}." if emailed
        else "No email service is configured: the code is printed in the server log." + (" Demo mode shows it here." if config.DEMO_ACCOUNTS else "")
    )
    return {"sent": True, "email_sent": emailed, "demo_code": code if config.DEMO_ACCOUNTS else None, "note": note}


class OtpVerify(BaseModel):
    email: str = Field(..., max_length=200)
    code: str = Field(..., max_length=12)


@router.post("/auth/otp/verify")
def otp_verify(body: OtpVerify, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().lower()
    row = db.scalar(select(M.LoginCode).where(M.LoginCode.email == email, M.LoginCode.used.is_(False)).order_by(M.LoginCode.id.desc()))
    if row is None or row.expires_at < A.utcnow() or row.attempts >= 5:
        raise HTTPException(401, "Code expired or not found. Request a new one.")
    row.attempts += 1
    if A._hash(body.code.strip()) != row.code_hash:
        db.commit()
        raise HTTPException(401, "Incorrect code.")
    row.used = True
    u = db.scalar(select(M.User).where(M.User.email == email))
    if u is None:
        u = M.User(id=f"USR-{secrets.token_hex(5)}", handle=f"citizen-{secrets.token_hex(3)}", display_name=email.split("@")[0], email=email,
                   role="citizen", status="active", created_at=A.utcnow())
        db.add(u)
        db.flush()
        A.audit(db, "citizen_registered", u.id, {"method": "email_code"}, actor=u.handle)
    if u.role in A.OFFICIAL_ROLES:
        raise HTTPException(403, "Officials must sign in through the investigator portal.")
    if u.status != "active":
        raise HTTPException(403, "This account is suspended.")
    return _start_session(db, response, request, u)


# ------------------------------------------------------------------ registration
class RegisterBody(BaseModel):
    email: str = Field(..., max_length=200)
    password: str = Field(..., max_length=200)
    display_name: str = Field(..., min_length=2, max_length=128)


def _validate_registration(db: Session, body: RegisterBody, conflict_detail: str) -> tuple[str, str]:
    """Validate and normalize registration fields, raising HTTPException on invalid or duplicate input."""
    email = body.email.strip().lower()
    display_name = body.display_name.strip()
    if len(display_name) < 2:
        raise HTTPException(400, "Display name must be at least 2 characters.")
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    if (p := A.password_problems(body.password)):
        raise HTTPException(400, p)
    if db.scalar(select(M.User).where(M.User.email == email)):
        raise HTTPException(409, conflict_detail)
    return email, display_name


@router.post("/auth/register")
def register_citizen(body: RegisterBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    email, display_name = _validate_registration(db, body, "An account with this email already exists. Sign in instead.")
    u = M.User(id=f"USR-{secrets.token_hex(5)}", handle=f"citizen-{secrets.token_hex(3)}", display_name=display_name, email=email, role="citizen",
               status="active", password_hash=A.hash_password(body.password), created_at=A.utcnow())
    db.add(u)
    A.audit(db, "citizen_registered", u.id, {"method": "password"}, actor=u.handle)
    db.flush()
    res = _start_session(db, response, request, u)
    cloud_memory.save_user(u)
    return res


class OfficialRegister(RegisterBody):
    requested_role: Literal["analyst", "investigator", "supervisor", "auditor"] = "investigator"
    organisation: str = Field("", max_length=160)
    badge_or_employee_id: str = Field("", max_length=80)
    note: str = Field("", max_length=500)


@router.post("/auth/register-official")
def register_official(body: OfficialRegister, bg: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, Any]:
    cloud_memory.sync_state(db)
    email, display_name = _validate_registration(db, body, "An account with this email already exists.")
    handle = re.sub(r"[^a-z0-9.]", "", email.split("@")[0])[:40] or "official"
    if db.scalar(select(M.User).where(M.User.handle == handle)):
        handle = f"{handle}.{secrets.token_hex(2)}"
    u = M.User(id=f"USR-{secrets.token_hex(5)}", handle=handle, display_name=display_name, email=email, role=body.requested_role, status="pending",
               password_hash=A.hash_password(body.password), created_at=A.utcnow(),
               requested_note=f"Organisation: {body.organisation} · ID: {body.badge_or_employee_id} · {body.note}".strip())
    db.add(u)
    A.audit(db, "official_registration_requested", u.id, {"requested_role": body.requested_role, "organisation": body.organisation}, actor=handle)
    admin_query = select(M.User).where(M.User.role == "admin", M.User.status == "active")
    if config.PRIMARY_ADMIN_EMAIL:
        admin_query = admin_query.where(M.User.email == config.PRIMARY_ADMIN_EMAIL)
    for admin in db.scalars(admin_query):
        pipeline.notify(db, "Official account awaiting approval", f"{display_name} ({email}) requested {body.requested_role} access.", "warning", "/admin", user_id=admin.id)
        bg.add_task(
            mailer.send_email,
            admin.email,
            "OMNIS X: New investigator approval request",
            f"{display_name} ({email}) requested {body.requested_role} access.\nOrganisation: {body.organisation or '—'}\nBadge/ID: {body.badge_or_employee_id or '—'}\n\nReview and approve or reject in the Admin Console (/admin).",
        )
    db.commit()
    cloud_memory.save_user(u)
    return {"status": "pending", "message": "Request received. An administrator must verify and approve your account before you can sign in. You will set up two-factor authentication at first sign-in."}


class PasswordResetRequest(BaseModel):
    email: str = Field(..., max_length=200)


class PasswordResetConfirm(BaseModel):
    email: str = Field(..., max_length=200)
    code: str = Field(..., max_length=12)
    new_password: str = Field(..., max_length=200)


@router.post("/auth/password-reset/request")
def password_reset_request(body: PasswordResetRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    if not mailer.configured():
        raise HTTPException(503, "Email service is not configured. Configure OMNIS_RESEND_API_KEY or OMNIS_SMTP_HOST to send password reset codes.")
    cloud_memory.sync_state(db)
    u = db.scalar(select(M.User).where(M.User.email == email, M.User.status == "active"))
    if u is not None:
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.add(M.LoginCode(email=f"reset:{email}", code_hash=A._hash(code), expires_at=A.utcnow() + timedelta(minutes=15)))
        A.audit(db, "password_reset_requested", u.id, {"via": "email"}, actor=u.handle)
        db.commit()
        if not mailer.send_email(
            email,
            "OMNIS X: Password reset verification code",
            f"Your OMNIS X password reset code is: {code}\n\nThis code expires in 15 minutes. If you did not request a reset, you can ignore this email.",
        ):
            raise HTTPException(503, "Could not deliver password reset email. Check email provider configuration.")
    return {"sent": True, "message": f"If an active account exists for {email}, a 6-digit password reset code has been sent."}


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(body: PasswordResetConfirm, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().lower()
    if (p := A.password_problems(body.new_password)):
        raise HTTPException(400, p)
    cloud_memory.sync_state(db)
    row = db.scalar(select(M.LoginCode).where(M.LoginCode.email == f"reset:{email}", M.LoginCode.used.is_(False)).order_by(M.LoginCode.id.desc()))
    if row is None or row.expires_at < A.utcnow() or row.attempts >= 5:
        raise HTTPException(401, "Reset code expired or not found. Request a new code.")
    row.attempts += 1
    if A._hash(body.code.strip()) != row.code_hash:
        db.commit()
        raise HTTPException(401, "Incorrect reset code.")
    u = db.scalar(select(M.User).where(M.User.email == email))
    if u is None or u.status != "active":
        raise HTTPException(403, "Account is not active.")
    row.used = True
    u.password_hash = A.hash_password(body.new_password)
    u.locked_until, u.failed_logins = None, 0
    for s in db.scalars(select(M.Session).where(M.Session.user_id == u.id, M.Session.revoked.is_(False))):
        s.revoked = True
    A.audit(db, "password_reset_completed", u.id, {}, actor=u.handle)
    db.commit()
    cloud_memory.save_user(u)
    return {"ok": True, "message": "Password updated. You can now sign in with your new password."}


# ------------------------------------------------------------------ session management
@router.get("/auth/me")
def me(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    uid = getattr(request.state, "user_id", None)
    u = db.get(M.User, uid) if uid else None
    if u is None:
        return {"user": None, "demo_accounts": config.DEMO_ACCOUNTS}
    data = A.user_public(u, db)
    is_approver = u.role == "admin" and (not config.PRIMARY_ADMIN_EMAIL or u.email.lower() == config.PRIMARY_ADMIN_EMAIL)
    if is_approver:
        cloud_memory.sync_state(db, force=False)
        data["pending_approvals"] = sum(1 for _ in db.scalars(select(M.User.id).where(M.User.status == "pending")))
    return {"user": data, "demo_accounts": config.DEMO_ACCOUNTS}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    token = request.cookies.get(config.SESSION_COOKIE)
    found = A.session_for(db, token)
    if found:
        found[0].revoked = True
        A.audit(db, "logout", found[1].id, {}, actor=found[1].handle)
        db.commit()
    response.delete_cookie(config.SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return {"ok": True}


@router.get("/auth/sessions")
def my_sessions(request: Request, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    current = A._hash(request.cookies.get(config.SESSION_COOKIE) or "")
    rows = db.scalars(select(M.Session).where(M.Session.user_id == ctx.user.id, M.Session.purpose == "session").order_by(M.Session.created_at.desc()).limit(50))
    return [{"id": s.id, "created_at": s.created_at.isoformat(), "expires_at": s.expires_at.isoformat(), "last_seen": s.last_seen.isoformat() if s.last_seen else None,
             "ip": s.ip, "user_agent": s.user_agent, "current": s.token_hash == current,
             "active": not s.revoked and s.expires_at > A.utcnow()} for s in rows]


@router.post("/auth/sessions/{sid}/revoke")
def revoke_session(sid: str, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    s = db.get(M.Session, sid)
    if s is None or s.user_id != ctx.user.id:
        raise HTTPException(404, "Session not found")
    s.revoked = True
    A.audit(db, "session_revoked", sid, {})
    db.commit()
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str
    new: str


@router.post("/auth/password")
def change_password(body: PasswordChange, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    u = db.get(M.User, ctx.user.id)
    if not A.verify_password(body.current, u.password_hash):
        raise HTTPException(400, "Current password is incorrect.")
    if (p := A.password_problems(body.new)):
        raise HTTPException(400, p)
    u.password_hash = A.hash_password(body.new)
    A.audit(db, "password_changed", u.id, {})
    db.commit()
    cloud_memory.save_user(u)
    return {"ok": True}


@router.get("/auth/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)) -> dict[str, Any]:
    if not config.DEMO_ACCOUNTS:
        return {"enabled": False, "accounts": []}
    rows = db.scalars(select(M.User).where(M.User.is_demo.is_(True), M.User.status == "active"))
    return {"enabled": True, "password": config.DEMO_PASSWORD,
            "accounts": [{"email": u.email, "role": u.role, "name": u.display_name, "portal": "official" if u.role in A.OFFICIAL_ROLES else "citizen"} for u in rows]}


# ------------------------------------------------------------------ access requests (need-to-know)
class AccessReqBody(BaseModel):
    investigation_id: str
    reason: str = Field(..., min_length=15, max_length=1000)


def _supervises(db: Session, u: M.User, inv: M.Investigation) -> bool:
    return u.role == "admin" or (u.role == "supervisor" and u.team_id is not None and inv.team_id == u.team_id)


@router.post("/access-requests")
def create_access_request(body: AccessReqBody, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = db.get(M.Investigation, body.investigation_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found")
    if inv.id in ctx.inv_ids:
        raise HTTPException(400, "You already have access to this investigation.")
    if db.scalar(select(M.AccessRequest).where(M.AccessRequest.user_id == ctx.user.id, M.AccessRequest.investigation_id == inv.id, M.AccessRequest.status == "pending")):
        raise HTTPException(409, "You already have a pending request for this investigation.")
    r = M.AccessRequest(id=M.next_id(db, "AR"), user_id=ctx.user.id, investigation_id=inv.id, reason=body.reason.strip(), created_at=A.utcnow())
    db.add(r)
    A.audit(db, "access_requested", inv.id, {"request": r.id, "reason": body.reason[:200]})
    for sup in db.scalars(select(M.User).where(M.User.status == "active")):
        if _supervises(db, sup, inv) and sup.role == "supervisor":
            pipeline.notify(db, f"Access request {r.id}", f"{ctx.user.display_name} requests access to {inv.id}: {body.reason[:120]}", "warning", "/admin?tab=access", user_id=sup.id)
    db.commit()
    return {"id": r.id, "status": r.status}


def _ar_view(db: Session, r: M.AccessRequest) -> dict[str, Any]:
    u = db.get(M.User, r.user_id)
    inv = db.get(M.Investigation, r.investigation_id)
    team = db.get(M.Team, inv.team_id) if inv and inv.team_id else None
    active = r.status == "approved" and r.expires_at is not None and r.expires_at > A.utcnow()
    return {"id": r.id, "investigation_id": r.investigation_id, "team": team.name if team else None, "requester": u.display_name if u else r.user_id,
            "requester_id": r.user_id, "reason": r.reason, "status": "expired" if (r.status == "approved" and not active) else r.status, "decided_by": r.decided_by,
            "decision_note": r.decision_note, "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "expires_at": r.expires_at.isoformat() if r.expires_at else None, "created_at": r.created_at.isoformat()}


@router.get("/access-requests")
def list_access_requests(ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = list(db.scalars(select(M.AccessRequest).order_by(M.AccessRequest.created_at.desc())))
    mine = [_ar_view(db, r) for r in rows if r.user_id == ctx.user.id]
    to_decide = [_ar_view(db, r) for r in rows if r.user_id != ctx.user.id and (inv := db.get(M.Investigation, r.investigation_id)) and _supervises(db, ctx.user, inv)]
    return {"mine": mine, "to_decide": to_decide}


class DecideBody(BaseModel):
    decision: Literal["approve", "deny"]
    note: str = Field("", max_length=500)
    hours: Optional[int] = None


@router.post("/access-requests/{rid}/decide")
def decide_access_request(rid: str, body: DecideBody, ctx: Ctx = Depends(require_official), db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(M.AccessRequest, rid)
    if r is None:
        raise HTTPException(404, "Request not found")
    inv = db.get(M.Investigation, r.investigation_id)
    if not _supervises(db, ctx.user, inv):
        raise HTTPException(403, "Only the case team's supervisor (or an admin) can decide this request.")
    if r.user_id == ctx.user.id:
        raise HTTPException(403, "You cannot approve your own request.")
    if r.status != "pending":
        raise HTTPException(400, f"Request already {r.status}.")
    r.status = "approved" if body.decision == "approve" else "denied"
    r.decided_by = ctx.user.handle
    r.decided_at = A.utcnow()
    r.decision_note = body.note
    if r.status == "approved":
        r.expires_at = A.utcnow() + timedelta(hours=max(1, min(720, body.hours or config.ACCESS_GRANT_HOURS)))
    requester = db.get(M.User, r.user_id)
    A.audit(db, f"access_{r.status}", inv.id, {"request": r.id, "requester": requester.handle if requester else r.user_id})
    pipeline.event(db, "human_review", f"Access request {r.id} {r.status}", actor="ANALYST", investigation_id=inv.id,
                   description=f"{requester.display_name if requester else r.user_id}: {r.reason}" + (f" — read access until {r.expires_at:%d %b %H:%M} UTC" if r.expires_at else ""),
                   why="Cross-case access is need-to-know, justified in writing and time-limited.")
    pipeline.notify(db, f"Access request {r.id} {r.status}", f"{inv.id}: {body.note or r.status}", "info", f"/lab?inv={inv.id}", user_id=r.user_id)
    db.commit()
    return _ar_view(db, r)
