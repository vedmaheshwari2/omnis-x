"""Optional server-side URL reputation lookup via VirusTotal or Google Safe Browsing.

OMNIS X never fetches or visits submitted URLs directly; queries go strictly to threat-intel APIs.
"""
from __future__ import annotations

import base64
from typing import Any

import httpx

from .. import config


def status() -> dict[str, Any]:
    if config.SAFE_BROWSING_API_KEY:
        return {"available": True, "provider": "google_safe_browsing", "note": "Google Safe Browsing API enabled. OMNIS never visits submitted URLs."}
    if config.VIRUSTOTAL_API_KEY:
        return {"available": True, "provider": "virustotal", "note": "VirusTotal URL reputation enabled. OMNIS never visits submitted URLs."}
    return {"available": False, "provider": "none", "note": "No external reputation source configured (set OMNIS_SAFE_BROWSING_API_KEY or OMNIS_VIRUSTOTAL_API_KEY). OMNIS never visits submitted URLs."}


def check_url(url: str) -> dict[str, Any]:
    if config.SAFE_BROWSING_API_KEY:
        r = httpx.post(
            f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={config.SAFE_BROWSING_API_KEY}",
            timeout=10.0,
            json={
                "client": {"clientId": "omnis-x", "clientVersion": config.APP_VERSION},
                "threatInfo": {
                    "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"],
                    "platformTypes": ["ANY_PLATFORM"],
                    "threatEntryTypes": ["URL"],
                    "threatEntries": [{"url": url}],
                },
            },
        )
        r.raise_for_status()
        matches = r.json().get("matches") or []
        return {
            "provider": "google_safe_browsing",
            "verdict": "malicious" if matches else "clean_or_unlisted",
            "matches": [m.get("threatType") for m in matches],
        }
    if config.VIRUSTOTAL_API_KEY:
        url_id = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")
        r = httpx.get(
            f"https://www.virustotal.com/api/v3/urls/{url_id}",
            timeout=10.0,
            headers={"x-apikey": config.VIRUSTOTAL_API_KEY},
        )
        if r.status_code == 404:
            return {"provider": "virustotal", "verdict": "unlisted", "stats": {}}
        r.raise_for_status()
        stats = (r.json().get("data") or {}).get("attributes", {}).get("last_analysis_stats", {})
        mal = int(stats.get("malicious", 0)) + int(stats.get("suspicious", 0))
        return {
            "provider": "virustotal",
            "verdict": "malicious" if mal > 0 else "clean_or_unlisted",
            "stats": stats,
        }
    raise RuntimeError("No URL reputation provider configured.")
