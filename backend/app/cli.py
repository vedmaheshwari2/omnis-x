"""Command-line administration.

    python -m app.cli create-admin --email you@agency.gov.in --name "Your Name"

Creates (or re-activates) a real administrator account. The password is read
interactively (never from the command line, so it is not left in shell history).
The admin enrols an authenticator app at first sign-in.
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys

from sqlalchemy import select

from . import models as M
from .auth import hash_password, password_problems
from .db import SessionLocal, init_db
from .seed import default_org_id


def create_admin(email: str, name: str, password: str | None = None) -> str:
    init_db()
    email = email.strip().lower()
    if password is None:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
    problems = password_problems(password)
    if problems:
        sys.exit("Password rejected: " + "; ".join(problems))
    with SessionLocal() as db:
        u = db.scalar(select(M.User).where(M.User.email == email))
        if u is None:
            handle = email.split("@")[0][:40]
            if db.scalar(select(M.User).where(M.User.handle == handle)):
                handle = f"{handle}-{secrets.token_hex(2)}"
            u = M.User(id=f"USR-{secrets.token_hex(5)}", email=email, handle=handle, display_name=name)
            db.add(u)
        u.display_name, u.role, u.status, u.is_demo = name, "admin", "active", False
        u.password_hash = hash_password(password)
        u.mfa_enabled, u.mfa_secret, u.failed_logins, u.locked_until = False, None, 0, None
        u.org_id = u.org_id or default_org_id(db)
        db.add(M.AuditEvent(actor="cli", action="admin_created", target=u.id, details={"email": email}))
        db.commit()
        return u.id


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin", help="create or reset an administrator account")
    c.add_argument("--email", required=True)
    c.add_argument("--name", default="Administrator")
    a = ap.parse_args(argv)
    if a.cmd == "create-admin":
        uid = create_admin(a.email, a.name)
        print(f"Administrator {uid} ready. Sign in at /login/official — you will be asked to set up two-factor authentication.")


if __name__ == "__main__":
    main()
