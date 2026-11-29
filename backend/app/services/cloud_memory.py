"""Persistent cross-instance memory backed by private Vercel Blob when running without an external SQL database."""
from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import config, models as M
from ..auth import utcnow

log = logging.getLogger("omnis.cloud_memory")

_sync_lock = threading.Lock()
_user_etags: dict[str, str] = {}
_orgs_etag: str | None = None
_last_sync_at: float = 0.0
_known_urls: dict[str, str] = {}
_blob_suspended: bool = False


def enabled() -> bool:
    return bool(not _blob_suspended and config.EPHEMERAL_SQLITE and os.getenv("BLOB_READ_WRITE_TOKEN"))


def is_suspended() -> bool:
    return _blob_suspended


def _handle_blob_error(exc: Exception) -> bool:
    """If Vercel Blob is suspended / returning 403 quota errors, disable Blob sync cleanly."""
    global _blob_suspended
    name = type(exc).__name__
    msg = str(exc).lower()
    if "suspended" in name.lower() or "suspended" in msg or "403" in msg or "forbidden" in msg:
        if not _blob_suspended:
            _blob_suspended = True
            log.warning("Vercel Blob store is suspended or inaccessible; disabling Blob sync (%s). Connect PostgreSQL (DATABASE_URL) for persistent storage.", name)
        return True
    return False


def _blob_client():
    from vercel.blob import sync as blob
    return blob


def _put_versioned_json(prefix: str, payload: Any) -> None:
    """Write a brand-new uncached blob under `<prefix>/<ts>-<rand>.json` and prune the prior blob."""
    global _last_sync_at
    blob = _blob_client()
    ts = int(time.time() * 1000)
    pathname = f"{prefix}/{ts:015d}-{secrets.token_hex(4)}.json"
    data = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    uploaded = blob.put_blob(
        pathname,
        data,
        access="private",
        content_type="application/json",
        add_random_suffix=False,
        allow_overwrite=False,
        cache_control_max_age=0,
    )
    prev_url = _known_urls.get(prefix)
    _known_urls[prefix] = uploaded.url
    _last_sync_at = 0.0  # ensure next read picks up fresh etag if needed
    stale_urls: list[str] = [prev_url] if prev_url and prev_url != uploaded.url else []
    if not stale_urls:
        for item in blob.query_blobs(prefix=f"{prefix}/"):
            if item.pathname != uploaded.pathname:
                stale_urls.append(item.url)
    if stale_urls:
        try:
            blob.delete_blob(stale_urls)
        except Exception:
            log.debug("Failed to prune stale blobs for %s", prefix, exc_info=True)


def _fetch_json(item: Any) -> Any:
    blob = _blob_client()
    sep = "&" if "?" in item.url else "?"
    url = f"{item.url}{sep}v={quote(str(item.etag or ''), safe='')}"
    raw = blob.get_blob(url, access="private").body
    return json.loads(raw)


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
        _put_versioned_json(f"state/users/{u.id}", payload)
    except Exception as exc:
        if not _handle_blob_error(exc):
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
        _put_versioned_json("state/orgs_teams", payload)
    except Exception as exc:
        if not _handle_blob_error(exc):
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


def _latest_user_items(items: list[Any]) -> list[Any]:
    """Keep only the newest blob per user ID when versioned paths (`state/users/<uid>/<ts>.json`) exist."""
    by_uid: dict[str, Any] = {}
    for item in items:
        p = item.pathname
        if not p.startswith("state/users/") or not p.endswith(".json"):
            continue
        rest = p[len("state/users/"):]
        uid = rest.split("/", 1)[0].removesuffix(".json")
        prev = by_uid.get(uid)
        # Prefer versioned (`uid/...`) over legacy (`uid.json`), and newer pathname/uploaded_at.
        if prev is None or ("/" in p and "/" not in prev.pathname) or (("/" in p) == ("/" in prev.pathname) and p > prev.pathname):
            by_uid[uid] = item
    return list(by_uid.values())


def sync_state(db: Session, *, force: bool = True) -> None:
    """Pull updated organisations, teams, and user/approval records from Vercel Blob into the local DB."""
    global _orgs_etag, _last_sync_at
    if not enabled():
        return
    with _sync_lock:
        if not force and (time.monotonic() - _last_sync_at) < 2.0:
            return
        blob = _blob_client()
        try:
            org_items = [i for i in blob.query_blobs(prefix="state/orgs_teams") if i.pathname.endswith(".json")]
            if org_items:
                item = max(org_items, key=lambda i: i.pathname)
                _known_urls["state/orgs_teams"] = item.url
                if item.etag != _orgs_etag:
                    data = _fetch_json(item)
                    for o in data.get("orgs", []):
                        if db.get(M.Organisation, o["id"]) is None and db.scalar(select(M.Organisation).where(M.Organisation.name == o["name"])) is None:
                            db.add(M.Organisation(id=o["id"], name=o["name"], is_demo=bool(o.get("is_demo", False)), created_at=_parse_dt(o.get("created_at"))))
                    db.flush()
                    for t in data.get("teams", []):
                        if db.get(M.Team, t["id"]) is None:
                            db.add(M.Team(id=t["id"], name=t["name"], org_id=t.get("org_id"), is_demo=bool(t.get("is_demo", False)), created_at=_parse_dt(t.get("created_at"))))
                    db.flush()
                    _orgs_etag = item.etag

            latest_items = _latest_user_items(list(blob.query_blobs(prefix="state/users/")))
            for item in latest_items:
                if _user_etags.get(item.pathname) == item.etag:
                    continue
                try:
                    rec = _fetch_json(item)
                except Exception as exc:
                    if _handle_blob_error(exc):
                        db.rollback()
                        return
                    # A concurrent write/delete can prune this version between query_blobs and get_blob.
                    log.debug("Skipping stale/missing user blob %s: %s", item.pathname, exc)
                    continue
                _known_urls[f"state/users/{rec.get('id')}"] = item.url
                email = (rec.get("email") or "").strip().lower()
                if not email or (config.PRIMARY_ADMIN_EMAIL and email == config.PRIMARY_ADMIN_EMAIL) or (rec.get("is_demo") and not config.DEMO_ACCOUNTS):
                    _user_etags[item.pathname] = item.etag
                    continue
                org_id = rec.get("org_id")
                if org_id and db.get(M.Organisation, org_id) is None:
                    org_id = None
                team_id = rec.get("team_id")
                if team_id and db.get(M.Team, team_id) is None:
                    team_id = None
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
                        team_id=team_id,
                        org_id=org_id,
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
                    u.team_id = team_id
                    u.org_id = org_id
                    u.mfa_secret = rec.get("mfa_secret", "")
                    u.mfa_enabled = bool(rec.get("mfa_enabled", False))
                    u.requested_note = rec.get("requested_note", "")
                db.flush()
                _user_etags[item.pathname] = item.etag

            _reconcile_approval_notifications(db)
            db.commit()
            _last_sync_at = time.monotonic()
        except Exception as exc:
            db.rollback()
            if not _handle_blob_error(exc):
                log.exception("Failed to sync state from Vercel Blob")


def delete_user(uid: str) -> None:
    """Remove persisted Blob records for a deleted user."""
    if not enabled():
        return
    blob = _blob_client()
    try:
        urls = [i.url for i in blob.query_blobs(prefix=f"state/users/{uid}/")]
        urls.extend(i.url for i in blob.query_blobs(prefix=f"state/users/{uid}.json") if i.pathname == f"state/users/{uid}.json")
        if urls:
            blob.delete_blob(urls)
        for k in [k for k in _user_etags if k.startswith(f"state/users/{uid}")]:
            _user_etags.pop(k, None)
    except Exception as exc:
        if not _handle_blob_error(exc):
            log.exception("Failed to delete user %s from Vercel Blob", uid)


def save_staged(token: str, manifest: dict[str, Any], files: dict[str, bytes]) -> None:
    """Persist a staged intake submission and its files across serverless instances."""
    if not enabled():
        return
    blob = _blob_client()
    try:
        blob.put_blob(
            f"state/staging/{token}/manifest.json",
            json.dumps(manifest).encode("utf-8"),
            access="private",
            content_type="application/json",
            add_random_suffix=False,
            allow_overwrite=True,
            cache_control_max_age=0,
        )
        for fname, raw in files.items():
            blob.put_blob(
                f"state/staging/{token}/{fname}",
                raw,
                access="private",
                content_type="application/octet-stream",
                add_random_suffix=False,
                allow_overwrite=True,
                cache_control_max_age=0,
            )
    except Exception as exc:
        if not _handle_blob_error(exc):
            log.exception("Failed to persist staged submission %s to Vercel Blob", token)


def load_staged(token: str, dest_dir: Any) -> dict[str, Any] | None:
    """Restore a staged intake submission from Vercel Blob into `dest_dir`."""
    if not enabled():
        return None
    blob = _blob_client()
    try:
        items = list(blob.query_blobs(prefix=f"state/staging/{token}/"))
        m_item = next((i for i in items if i.pathname == f"state/staging/{token}/manifest.json"), None)
        if m_item is None:
            return None
        dest_dir.mkdir(parents=True, exist_ok=True)
        manifest = _fetch_json(m_item)
        (dest_dir / "manifest.json").write_text(json.dumps(manifest))
        for item in items:
            if item.pathname == m_item.pathname:
                continue
            fname = item.pathname.rsplit("/", 1)[-1]
            sep = "&" if "?" in item.url else "?"
            raw = blob.get_blob(f"{item.url}{sep}v={quote(str(item.etag or ''), safe='')}", access="private").body
            (dest_dir / fname).write_bytes(raw)
        return manifest
    except Exception as exc:
        if not _handle_blob_error(exc):
            log.exception("Failed to restore staged submission %s from Vercel Blob", token)
        return None


def delete_staged(token: str) -> None:
    """Delete staged blobs after commit."""
    if not enabled():
        return
    blob = _blob_client()
    try:
        urls = [i.url for i in blob.query_blobs(prefix=f"state/staging/{token}/")]
        if urls:
            blob.delete_blob(urls)
    except Exception:
        log.debug("Failed to delete staged blobs for %s", token, exc_info=True)


def save_evidence(stored_path: str, data: bytes) -> None:
    """Persist sanitized/stored evidence binary to private Vercel Blob."""
    if not enabled() or not stored_path:
        return
    blob = _blob_client()
    norm = stored_path.replace("\\", "/").lstrip("/")
    try:
        blob.put_blob(
            f"state/evidence/{norm}",
            data,
            access="private",
            content_type="application/octet-stream",
            add_random_suffix=False,
            allow_overwrite=True,
            cache_control_max_age=0,
        )
    except Exception as exc:
        if not _handle_blob_error(exc):
            log.exception("Failed to persist evidence %s to Vercel Blob", norm)


def load_evidence(stored_path: str) -> bytes | None:
    """Load an evidence binary from local cache or private Vercel Blob."""
    if not stored_path:
        return None
    local = config.EVIDENCE_DIR / stored_path
    if local.exists():
        return local.read_bytes()
    if not enabled():
        return None
    blob = _blob_client()
    norm = stored_path.replace("\\", "/").lstrip("/")
    try:
        items = list(blob.query_blobs(prefix=f"state/evidence/{norm}"))
        match = next((i for i in items if i.pathname == f"state/evidence/{norm}"), None)
        if match is None:
            return None
        sep = "&" if "?" in match.url else "?"
        data = blob.get_blob(f"{match.url}{sep}v={quote(str(match.etag or ''), safe='')}", access="private").body
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        return data
    except Exception as exc:
        if not _handle_blob_error(exc):
            log.exception("Failed to load evidence %s from Vercel Blob", norm)
        return None


def delete_evidence_prefix(inc_id: str) -> None:
    """Delete stored evidence blobs for an incident."""
    if not enabled() or not inc_id:
        return
    blob = _blob_client()
    try:
        urls = [i.url for i in blob.query_blobs(prefix=f"state/evidence/{inc_id}/")]
        if urls:
            blob.delete_blob(urls)
    except Exception:
        log.debug("Failed to delete evidence blobs for %s", inc_id, exc_info=True)


def clear_all_evidence() -> None:
    """Delete all stored evidence blobs (used by admin data reset)."""
    if not enabled():
        return
    blob = _blob_client()
    try:
        urls = [i.url for i in blob.query_blobs(prefix="state/evidence/")]
        if urls:
            blob.delete_blob(urls)
    except Exception:
        log.debug("Failed to clear all evidence blobs", exc_info=True)
