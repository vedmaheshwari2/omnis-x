"""Optional outbound email delivery (Resend API or SMTP). Never raises into request handlers."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from typing import Any

from .. import config

log = logging.getLogger("omnis.mailer")


def provider() -> str:
    if config.RESEND_API_KEY:
        return "resend"
    if config.SMTP_HOST:
        return "smtp"
    return "none"


def configured() -> bool:
    return provider() != "none"


def status() -> dict[str, Any]:
    p = provider()
    if p == "none":
        return {"available": False, "provider": "none", "note": "Set OMNIS_RESEND_API_KEY or OMNIS_SMTP_HOST to send email alerts and OTP codes."}
    return {"available": True, "provider": p}


def send_email(to: str, subject: str, text_body: str) -> bool:
    """Send a plain-text email if configured. Returns True on delivery, False otherwise."""
    p = provider()
    if p == "none" or not to:
        return False
    try:
        if p == "resend":
            import httpx

            r = httpx.post(
                "https://api.resend.com/emails",
                timeout=10.0,
                headers={"Authorization": f"Bearer {config.RESEND_API_KEY}", "Content-Type": "application/json"},
                json={"from": config.EMAIL_FROM, "to": [to], "subject": subject, "text": text_body},
            )
            r.raise_for_status()
            return True
        msg = EmailMessage()
        msg["From"] = config.EMAIL_FROM
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text_body)
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            if config.SMTP_USER and config.SMTP_PASS:
                smtp.login(config.SMTP_USER, config.SMTP_PASS)
            smtp.send_message(msg)
        return True
    except Exception:
        log.exception("Failed to send email to %s via %s", to, p)
        return False
