"""Request-level protections: optional bearer auth, CSRF custom-header check, rate limiting, security headers."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .. import config
from ..auth import current_actor, current_ip, session_for, utcnow
from ..db import SessionLocal, ensure_db

CLIENT_HEADER = "X-OMNIS-Client"
LIMITS = {  # bucket: (requests, seconds)
    "auth": (20, 60), "community": (12, 60), "intake": (40, 60), "assistant": (60, 60), "write": (240, 60), "read": (1200, 60),
}


class RateLimiter:
    def __init__(self) -> None:
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, bucket: str) -> tuple[bool, int]:
        n, window = LIMITS[bucket]
        now = time.monotonic()
        with self.lock:
            q = self.hits[(key, bucket)]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= n:
                return False, int(window - (now - q[0])) + 1
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


limiter = RateLimiter()


def _bucket(path: str, method: str) -> str:
    if method in ("GET", "HEAD", "OPTIONS"):
        return "read"
    if path.startswith("/api/auth/login") or path.startswith("/api/auth/otp") or path.startswith("/api/auth/mfa") or path.startswith("/api/auth/register"):
        return "auth"
    if path.startswith("/api/community"):
        return "community"
    if path.startswith("/api/intake") or path.endswith("/evidence"):
        return "intake"
    if path.startswith("/api/assistant"):
        return "assistant"
    return "write"


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        request.state.user_id = None
        if path.startswith("/api/"):
            ip = request.client.host if request.client else "local"
            current_ip.set(ip)
            current_actor.set("anonymous")
            token = request.cookies.get(config.SESSION_COOKIE)
            authz = request.headers.get("authorization", "")
            if not token and authz.lower().startswith("bearer "):
                token = authz[7:].strip()
            if token:
                ensure_db()
                db = SessionLocal()
                try:
                    found = session_for(db, token)
                    if found:
                        sess, user = found
                        request.state.user_id = user.id
                        current_actor.set(user.handle)
                        if not sess.last_seen or (utcnow() - sess.last_seen).total_seconds() > 60:
                            sess.last_seen = utcnow()
                            db.commit()
                finally:
                    db.close()
            if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.headers.get(CLIENT_HEADER) != "web":
                # Browsers cannot send custom headers cross-origin without a CORS preflight, so this blocks CSRF.
                return JSONResponse({"detail": f"Missing {CLIENT_HEADER} header (CSRF protection)."}, status_code=403)
            length = request.headers.get("content-length")
            if length and int(length) > config.MAX_UPLOAD_BYTES * config.MAX_FILES_PER_INCIDENT + 2_000_000:
                return JSONResponse({"detail": "Request too large."}, status_code=413)
            key = request.client.host if request.client else "local"
            ok, retry = limiter.allow(key, _bucket(path, request.method))
            if not ok:
                return JSONResponse({"detail": "Rate limit exceeded. Please slow down."}, status_code=429, headers={"Retry-After": str(retry)})
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not path.startswith("/api/"):
            response.headers.setdefault("Content-Security-Policy",
                                        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'")
        return response
