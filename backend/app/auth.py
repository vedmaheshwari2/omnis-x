"""Authentication primitives (standard library only): scrypt password hashing, RFC 6238 TOTP,
opaque server-side sessions, and the per-request "current actor" used for audit attribution."""
from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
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


def create_session(db: Session, user: M.User, ip: str, ua: str, purpose: str = "session", minutes: float | None = None) -> str:
    token = secrets.token_urlsafe(32)
    t = utcnow()
    db.add(M.Session(id=secrets.token_hex(8), token_hash=_hash(token), user_id=user.id, mfa_passed=purpose == "session", purpose=purpose,
                     created_at=t, expires_at=t + timedelta(minutes=minutes if minutes else config.SESSION_HOURS * 60), last_seen=t,
                     ip=ip[:64], user_agent=ua[:300]))
    return token


def session_for(db: Session, token: str | None, purpose: str = "session") -> tuple[M.Session, M.User] | None:
    if not token:
        return None
    s = db.scalar(select(M.Session).where(M.Session.token_hash == _hash(token)))
    if s is None or s.revoked or s.purpose != purpose or s.expires_at < utcnow():
        return None
    u = db.get(M.User, s.user_id)
    if u is None or u.status != "active":
        return None
    return s, u


def needs_mfa(u: M.User) -> bool:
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
