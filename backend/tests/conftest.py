import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="omnis-test-")
os.environ["OMNIS_DATA_DIR"] = _TMP
os.environ.pop("OMNIS_LLM_PROVIDER", None)
os.environ.pop("OMNIS_AUTH_TOKEN", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.security import limiter  # noqa: E402
from app.db import SessionLocal, reset_db  # noqa: E402
from app.main import app  # noqa: E402

H = {"X-OMNIS-Client": "web"}


DEMO_PW = "Omnis@123"


def login(c, email, portal="official"):
    r = c.post("/api/auth/login", json={"email": email, "password": DEMO_PW, "portal": portal}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def client():
    """Signed in as the demo Team A supervisor (full access to Team A cases and the triage queue)."""
    reset_db()
    limiter.reset()
    with TestClient(app) as c:
        login(c, "supervisor.a@omnis.demo")
        yield c


@pytest.fixture()
def anon():
    reset_db()
    limiter.reset()
    with TestClient(app) as c:
        yield c


def new_client(email=None, portal="official"):
    c = TestClient(app)
    c.__enter__()
    if email:
        login(c, email, portal)
    return c


@pytest.fixture()
def db():
    reset_db()
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def submit(client, text="", files=None, **details):
    data = {"text": text}
    r = client.post("/api/intake/stage", data=data, files=files or [], headers=H)
    assert r.status_code == 200, r.text
    st = r.json()
    body = {"token": st["token"], "title": details.pop("title", "Test incident"), "source_type": details.pop("source_type", "sms"), **details}
    r = client.post("/api/intake/commit", json=body, headers=H)
    assert r.status_code == 200, r.text
    return r.json()
