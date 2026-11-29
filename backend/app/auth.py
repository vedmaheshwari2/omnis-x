"""Authentication primitives (standard library only): scrypt password hashing, RFC 6238 TOTP,
opaque server-side sessions, and the per-request "current actor" used for audit attribution."""
from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import json
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, models as M

current_actor: contextvars.ContextVar[str] = contextvars.ContextVar("omnis_actor", default="system")
current_ip: contextvars.ContextVar[str] = contextvars.ContextVar("omnis_ip", default="")

OFFICIAL_ROLES = {"analyst", "investigator", "supervisor", "auditor", "admin"}
ROLES = ["citizen", *sorted(OFFICIAL_ROLES)]
MFA_REQUIRED_ROLES = OFFICIAL_ROLES
MAX_FAILED = 5
LOCK_MINUTES = 15


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- passwords
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 2 ** 14, 8, 1
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


def password_problems(pw: str) -> str | None:
    if len(pw) < 10:
        return "Password must be at least 10 characters."
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        return "Use upper- and lower-case letters and at least one digit."
    return None


# ---------------------------------------------------------------- TOTP (RFC 6238)
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_code(secret: str, for_time: float | None = None, step: int = 30, digits: int = 6) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step)
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    code = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return f"{code:0{digits}d}"


def verify_totp(secret: str, code: str, window: int = 1) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not secret or not code.isdigit():
        return False
    now = time.time()
    return any(hmac.compare_digest(totp_code(secret, now + k * 30), code) for k in range(-window, window + 1))


def otpauth_uri(secret: str, email: str) -> str:
    return f"otpauth://totp/OMNIS%20X:{quote(email)}?secret={secret}&issuer=OMNIS%20X&digits=6&period=30"


# ---------------------------------------------------------------- sessions
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _sign_session_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(config.SIGNING_KEY, body.encode(), hashlib.sha256).hexdigest()
    return f"v1.{body}.{sig}"


def _verify_session_payload(token: str, purpose: str) -> dict[str, Any] | None:
    if not token.startswith("v1."):
        return None
    parts = token.split(".", 2)
    if len(parts) != 3:
        return None
    _, body, sig = parts
    expected = hmac.new(config.SIGNING_KEY, body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
    except Exception:
        return None
    if payload.get("purpose") != purpose or int(payload.get("exp", 0)) <= int(time.time()):
        return None
    return payload


def create_session(db: Session, user: M.User, ip: str, ua: str, purpose: str = "session", minutes: float | None = None) -> str:
    t = utcnow()
    expires_at = t + timedelta(minutes=minutes if minutes else config.SESSION_HOURS * 60)
    sid = secrets.token_hex(8)
    if config.EPHEMERAL_SQLITE:
        exp_ts = int((expires_at.replace(tzinfo=timezone.utc)).timestamp())
        token = _sign_session_payload({
            "jti": secrets.token_hex(8),
            "sid": sid,
            "uid": user.id,
            "email": user.email,
            "handle": user.handle,
            "display_name": user.display_name,
            "role": user.role,
            "team_id": user.team_id,
            "org_id": user.org_id,
            "mfa_enabled": bool(user.mfa_enabled),
            "is_demo": bool(user.is_demo),
            "purpose": purpose,
            "exp": exp_ts,
        })
    else:
        token = secrets.token_urlsafe(32)
    db.add(M.Session(id=sid, token_hash=_hash(token), user_id=user.id, mfa_passed=purpose == "session", purpose=purpose,
                     created_at=t, expires_at=expires_at, last_seen=t,
                     ip=ip[:64], user_agent=ua[:300]))
    return token


def session_for(db: Session, token: str | None, purpose: str = "session") -> tuple[M.Session, M.User] | None:
    if not token:
        return None
    s = db.scalar(select(M.Session).where(M.Session.token_hash == _hash(token)))
    if s is not None:
        if s.revoked or s.purpose != purpose or s.expires_at < utcnow():
            return None
        u = db.get(M.User, s.user_id)
        if u is None or u.status != "active":
            return None
        return s, u
    if not config.EPHEMERAL_SQLITE:
        return None
    payload = _verify_session_payload(token, purpose)
    if not payload:
        return None
    u = db.get(M.User, payload.get("uid", "")) or db.scalar(select(M.User).where(M.User.email == payload.get("email", "")))
    if u is None:
        try:
            org_id = payload.get("org_id")
            if org_id and db.get(M.Organisation, org_id) is None:
                org_id = None
            team_id = payload.get("team_id")
            if team_id and db.get(M.Team, team_id) is None:
                team_id = None
            role = str(payload.get("role", "citizen"))[:32]
            if role in ("analyst", "investigator", "supervisor") and not team_id:
                orgs = list(db.scalars(select(M.Organisation).where(M.Organisation.is_demo.is_(False))))
                if len(orgs) == 1:
                    org_id = orgs[0].id
                    teams = list(db.scalars(select(M.Team).where(M.Team.org_id == org_id, M.Team.is_demo.is_(False))))
                    if len(teams) == 1:
                        team_id = teams[0].id
            u = M.User(
                id=str(payload["uid"])[:32],
                handle=str(payload["handle"])[:64],
                display_name=str(payload["display_name"])[:128],
                email=str(payload["email"])[:200],
                role=role,
                team_id=team_id,
                org_id=org_id,
                mfa_enabled=bool(payload.get("mfa_enabled", False)),
                is_demo=bool(payload.get("is_demo", False)),
                status="active",
                created_at=utcnow(),
            )
            db.add(u)
            db.flush()
        except IntegrityError:
            db.rollback()
            u = db.get(M.User, payload.get("uid", "")) or db.scalar(select(M.User).where(M.User.email == payload.get("email", "")))
    if u is None or u.status != "active":
        return None
    t = utcnow()
    expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc).replace(tzinfo=None)
    s = M.Session(
        id=str(payload.get("sid") or secrets.token_hex(8))[:24],
        token_hash=_hash(token),
        user_id=u.id,
        mfa_passed=purpose == "session",
        purpose=purpose,
        created_at=t,
        expires_at=expires_at,
        last_seen=t,
        ip=current_ip.get()[:64],
        user_agent="",
    )
    try:
        db.add(s)
        db.commit()
    except IntegrityError:
        db.rollback()
        s = db.scalar(select(M.Session).where(M.Session.token_hash == _hash(token)))
        if s is None or s.revoked or s.purpose != purpose or s.expires_at < utcnow():
            return None
    return s, u


def needs_mfa(u: M.User) -> bool:
    if config.PRIMARY_ADMIN_NO_MFA and config.PRIMARY_ADMIN_EMAIL and u.email.lower() == config.PRIMARY_ADMIN_EMAIL:
        return False
    return u.role in MFA_REQUIRED_ROLES and not u.is_demo


def user_public(u: M.User, db: Session | None = None) -> dict[str, Any]:
    team = db.get(M.Team, u.team_id) if (db is not None and u.team_id) else None
    org = db.get(M.Organisation, u.org_id) if (db is not None and u.org_id) else None
    return {"id": u.id, "handle": u.handle, "display_name": u.display_name, "email": u.email, "role": u.role, "status": u.status,
            "team_id": u.team_id, "team": team.name if team else None, "org_id": u.org_id, "org": org.name if org else None,
            "mfa_enabled": u.mfa_enabled, "is_demo": u.is_demo, "is_official": u.role in OFFICIAL_ROLES,
            "last_login": u.last_login.isoformat() if u.last_login else None, "created_at": u.created_at.isoformat() if u.created_at else None}


def audit(db: Session, action: str, target: str = "", details: dict | None = None, actor: str | None = None) -> None:
    db.add(M.AuditEvent(action=action, target=target, details=details or {}, actor=actor or current_actor.get(), ip=current_ip.get(), at=utcnow()))
