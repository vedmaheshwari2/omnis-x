"""Runtime configuration. All secrets come from environment variables — never hardcode them."""
from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_ON_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_DEFAULT_DATA_DIR = Path(tempfile.gettempdir()) / "omnis-data" if _ON_VERCEL else BASE_DIR / "data"
DATA_DIR = Path(os.getenv("OMNIS_DATA_DIR", str(_DEFAULT_DATA_DIR)))
EVIDENCE_DIR = DATA_DIR / "evidence"
DATA_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)


def _database_url() -> str:
    url = os.getenv("OMNIS_DATABASE_URL") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if url:
        if url.startswith("postgres://"):
            return "postgresql://" + url[len("postgres://"):]
        return url
    return f"sqlite:///{DATA_DIR / 'omnis.db'}"


DATABASE_URL = _database_url()
EPHEMERAL_SQLITE = _ON_VERCEL and DATABASE_URL.startswith("sqlite")

MAX_UPLOAD_BYTES = int(os.getenv("OMNIS_MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_FILES_PER_INCIDENT = int(os.getenv("OMNIS_MAX_FILES", "8"))
MAX_TEXT_CHARS = 50_000

# Optional LLM provider. "none" keeps OMNIS fully deterministic.
LLM_PROVIDER = os.getenv("OMNIS_LLM_PROVIDER", "none").lower()  # none | anthropic | openai | vercel
LLM_API_KEY = os.getenv("OMNIS_LLM_API_KEY") or (os.getenv("AI_GATEWAY_API_KEY", "") if LLM_PROVIDER == "vercel" else "")
LLM_MODEL = os.getenv("OMNIS_LLM_MODEL", "")
LLM_TIMEOUT_S = float(os.getenv("OMNIS_LLM_TIMEOUT", "20"))

# Optional email delivery (Resend or SMTP). Unconfigured keeps local/log-only mode.
RESEND_API_KEY = os.getenv("OMNIS_RESEND_API_KEY", "")
SMTP_HOST = os.getenv("OMNIS_SMTP_HOST", "")
SMTP_PORT = int(os.getenv("OMNIS_SMTP_PORT", "587"))
SMTP_USER = os.getenv("OMNIS_SMTP_USER", "")
SMTP_PASS = os.getenv("OMNIS_SMTP_PASS", "")
EMAIL_FROM = os.getenv("OMNIS_EMAIL_FROM", "OMNIS X <onboarding@resend.dev>")

# Optional URL reputation (VirusTotal or Google Safe Browsing). OMNIS never visits submitted URLs directly.
VIRUSTOTAL_API_KEY = os.getenv("OMNIS_VIRUSTOTAL_API_KEY", "")
SAFE_BROWSING_API_KEY = os.getenv("OMNIS_SAFE_BROWSING_API_KEY", "")

# Accounts. Demo accounts are disabled in production (Vercel) unless explicitly enabled with OMNIS_DEMO_ACCOUNTS=1.
DEMO_ACCOUNTS = os.getenv("OMNIS_DEMO_ACCOUNTS", "0" if _ON_VERCEL else "1") != "0"
DEMO_PASSWORD = "Omnis@123"
PRIMARY_ADMIN_EMAIL = os.getenv("OMNIS_PRIMARY_ADMIN_EMAIL", "").strip().lower()
PRIMARY_ADMIN_PASSWORD = os.getenv("OMNIS_PRIMARY_ADMIN_PASSWORD", "")
PRIMARY_ADMIN_NAME = os.getenv("OMNIS_PRIMARY_ADMIN_NAME", "OMNIS Administrator")
PRIMARY_ADMIN_NO_MFA = os.getenv("OMNIS_PRIMARY_ADMIN_NO_MFA", "0") == "1"
SESSION_HOURS = float(os.getenv("OMNIS_SESSION_HOURS", "8"))
COOKIE_SECURE = os.getenv("OMNIS_COOKIE_SECURE", "1" if _ON_VERCEL else "0") == "1"  # set to 1 behind HTTPS
SESSION_COOKIE = "omnis_session"
ACCESS_GRANT_HOURS = int(os.getenv("OMNIS_ACCESS_GRANT_HOURS", "72"))
AUTH_TOKEN = ""  # legacy shared token removed: per-user sessions replace it

# Optional sentence-embedding model (requires `sentence-transformers`). Falls back to TF-IDF.
EMBEDDINGS_MODEL = os.getenv("OMNIS_EMBEDDINGS_MODEL", "")

FRONTEND_DIST = Path(os.getenv("OMNIS_FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist")))

CORS_ORIGINS = [o for o in os.getenv("OMNIS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]


def _privacy_salt() -> str:
    """Per-installation salt used to hash phone numbers / personal identifiers so they can be
    correlated without being stored in clear text."""
    env = os.getenv("OMNIS_PRIVACY_SALT")
    if env:
        return env
    path = DATA_DIR / ".privacy_salt"
    if path.exists():
        return path.read_text().strip()
    salt = secrets.token_hex(16)
    path.write_text(salt)
    return salt


PRIVACY_SALT = _privacy_salt()


def _signing_key() -> bytes:
    """HMAC key used to sign prosecution packages (OMNIS_SIGNING_KEY or a per-installation key)."""
    env = os.getenv("OMNIS_SIGNING_KEY")
    if env:
        return env.encode()
    path = DATA_DIR / ".signing_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip().encode()


SIGNING_KEY = _signing_key()
APP_VERSION = "1.0.0"
DNA_SCHEMA_VERSION = "1.0"
