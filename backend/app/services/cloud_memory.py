"""Persistent cross-instance memory backed by private Vercel Blob when running without an external SQL database."""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import config, models as M
from ..auth import utcnow

log = logging.getLogger("omnis.cloud_memory")

_sync_lock = threading.Lock()
_user_etags: dict[str, str] = {}
_orgs_etag: str | None = None


def enabled() -> bool:
    return bool(config.EPHEMERAL_SQLITE and os.getenv("BLOB_READ_WRITE_TOKEN"))


def _blob_client():
    from vercel.blob import sync as blob
    return blob


def _put_json(pathname: str, payload: Any) -> None:
    blob = _blob_client()
    data = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    blob.put_blob(
        pathname,
        data,
        access="private",
        content_type="application/json",
        add_random_suffix=False,
        allow_overwrite=True,
        cache_control_max_age=0,
    )


def save_user(u: M.User) -> None:
    """Persist a user record (including pending/approved/rejected state) to private Vercel Blob."""
    if not enabled() or u.is_demo:
        return
    if config.PRIMARY_ADMIN_EMAIL and u.email.lower() == config.PRIMARY_ADMIN_EMAIL:
        return
    payload = {
        "id": u.id,
        "handle": u.handle,
        "display_name": u.display_name,
        "email": u.email,
        "role": u.role,
        "is_demo": bool(u.is_demo),
        "password_hash": u.password_hash or "",
        "status": u.status,
        "team_id": u.team_id,
        "org_id": u.org_id,
        "mfa_secret": u.mfa_secret or "",
        "mfa_enabled": bool(u.mfa_enabled),
        "requested_note": u.requested_note or "",
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }
    try:
        _put_json(f"state/users/{u.id}.json", payload)
    except Exception:
        log.exception("Failed to persist user %s to Vercel Blob", u.id)


def save_orgs_teams(db: Session) -> None:
    """Persist organisations and teams to private Vercel Blob."""
    if not enabled():
        return
    payload = {
        "orgs": [
            {"id": o.id, "name": o.name, "is_demo": bool(o.is_demo), "created_at": o.created_at.isoformat() if o.created_at else None}
            for o in db.scalars(select(M.Organisation))
        ],
        "teams": [
            {"id": t.id, "name": t.name, "org_id": t.org_id, "is_demo": bool(t.is_demo), "created_at": t.created_at.isoformat() if t.created_at else None}
            for t in db.scalars(select(M.Team))
        ],
    }
    try:
        _put_json("state/orgs_teams.json", payload)
    except Exception:
        log.exception("Failed to persist orgs/teams to Vercel Blob")


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return utcnow()
    try:
        return datetime.fromisoformat(val)
    except Exception:
        return utcnow()


def _reconcile_approval_notifications(db: Session) -> None:
    """Ensure pending official approval notifications exist only for the primary admin and match current pending users."""
    if not config.PRIMARY_ADMIN_EMAIL:
        return
    primary = db.scalar(select(M.User).where(M.User.email == config.PRIMARY_ADMIN_EMAIL))
    if primary is None:
        return
    db.execute(
        delete(M.Notification).where(
            M.Notification.title == "Official account awaiting approval",
            M.Notification.user_id != primary.id,
        )
    )
    pending_users = list(db.scalars(select(M.User).where(M.User.status == "pending")))
    pending_emails = {u.email.lower(): u for u in pending_users}
    existing_notes = list(
        db.scalars(
            select(M.Notification).where(
                M.Notification.title == "Official account awaiting approval",
                M.Notification.user_id == primary.id,
            )
        )
    )
    existing_emails: set[str] = set()
    for n in existing_notes:
        matched = next((em for em in pending_emails if f"({em})" in n.body.lower()), None)
        if matched is None:
            db.delete(n)
        else:
            existing_emails.add(matched)
    for em, u in pending_emails.items():
        if em not in existing_emails:
            db.add(
                M.Notification(
                    title="Official account awaiting approval",
                    body=f"{u.display_name} ({u.email}) requested {u.role} access.",
                    level="warning",
                    link="/admin",
                    user_id=primary.id,
                    created_at=u.created_at or utcnow(),
                )
            )


def sync_state(db: Session) -> None:
    """Pull updated organisations, teams, and user/approval records from Vercel Blob into the local DB."""
    global _orgs_etag
    if not enabled():
        return
    blob = _blob_client()
    with _sync_lock:
        try:
            org_items = list(blob.query_blobs(prefix="state/orgs_teams.json"))
            if org_items:
                item = org_items[0]
                if item.etag != _orgs_etag:
                    raw = blob.get_blob(item.url, access="private").body
                    data = json.loads(raw)
                    for o in data.get("orgs", []):
                        if db.get(M.Organisation, o["id"]) is None and db.scalar(select(M.Organisation).where(M.Organisation.name == o["name"])) is None:
                            db.add(M.Organisation(id=o["id"], name=o["name"], is_demo=bool(o.get("is_demo", False)), created_at=_parse_dt(o.get("created_at"))))
                    db.flush()
                    for t in data.get("teams", []):
                        if db.get(M.Team, t["id"]) is None:
                            db.add(M.Team(id=t["id"], name=t["name"], org_id=t.get("org_id"), is_demo=bool(t.get("is_demo", False)), created_at=_parse_dt(t.get("created_at"))))
                    db.flush()
                    _orgs_etag = item.etag

            for item in blob.query_blobs(prefix="state/users/"):
                if not item.pathname.endswith(".json"):
                    continue
                if _user_etags.get(item.pathname) == item.etag:
                    continue
                raw = blob.get_blob(item.url, access="private").body
                rec = json.loads(raw)
                email = (rec.get("email") or "").strip().lower()
                if not email or (config.PRIMARY_ADMIN_EMAIL and email == config.PRIMARY_ADMIN_EMAIL):
                    _user_etags[item.pathname] = item.etag
                    continue
                u = db.get(M.User, rec["id"]) or db.scalar(select(M.User).where(M.User.email == email))
                if u is None:
                    u = M.User(
                        id=rec["id"],
                        handle=rec["handle"],
                        display_name=rec["display_name"],
                        email=email,
                        role=rec["role"],
                        is_demo=bool(rec.get("is_demo", False)),
                        password_hash=rec.get("password_hash", ""),
                        status=rec.get("status", "pending"),
                        team_id=rec.get("team_id"),
                        org_id=rec.get("org_id"),
                        mfa_secret=rec.get("mfa_secret", ""),
                        mfa_enabled=bool(rec.get("mfa_enabled", False)),
                        requested_note=rec.get("requested_note", ""),
                        created_at=_parse_dt(rec.get("created_at")),
                    )
                    db.add(u)
                else:
                    u.handle = rec["handle"]
                    u.display_name = rec["display_name"]
                    u.role = rec["role"]
                    u.status = rec.get("status", u.status)
                    if rec.get("password_hash"):
                        u.password_hash = rec["password_hash"]
                    u.team_id = rec.get("team_id")
                    u.org_id = rec.get("org_id")
                    u.mfa_secret = rec.get("mfa_secret", "")
                    u.mfa_enabled = bool(rec.get("mfa_enabled", False))
                    u.requested_note = rec.get("requested_note", "")
                db.flush()
                _user_etags[item.pathname] = item.etag

            _reconcile_approval_notifications(db)
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Failed to sync state from Vercel Blob")
