"""SENTINEL — safe, offline URL structure analysis.

OMNIS never opens, resolves, fetches, scans or probes a URL. It analyses only the string itself,
plus any reference data the analyst supplied manually. Every URL is stored and displayed defanged.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

URL_RE = re.compile(r"(?i)\b((?:h[tx]{2}ps?|ftp)(?:://|\[:\]//)[^\s<>\"'()]+|www(?:\.|\[\.\])[^\s<>\"'()]+)")
BARE_DOMAIN_RE = re.compile(r"(?i)(?<![@\w.-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.|\[\.\]))+(?:com|net|org|in|io|co|xyz|top|info|online|site|live|click|app|example|test|me|edu|ac\.in|co\.in|gov\.in)(?:/[^\s<>\"'()]*)?)(?![\w-])")

MULTI_PART_SUFFIXES = {"co.in", "ac.in", "gov.in", "org.in", "net.in", "co.uk", "ac.uk", "gov.uk", "org.uk", "com.au", "co.jp", "com.br", "edu.in", "res.in"}
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "ow.ly", "shorturl.at", "tiny.cc", "rebrand.ly"}
COMMON_SERVICES = {"google.com", "docs.google.com", "drive.google.com", "forms.gle", "microsoft.com", "office.com", "sharepoint.com",
                   "dropbox.com", "github.io", "netlify.app", "vercel.app", "wa.me", "whatsapp.com", "t.me", "linktr.ee", "notion.site"}
FREQUENTLY_ABUSED_TLDS = {"xyz", "top", "click", "zip", "icu", "live", "rest", "cam", "buzz", "monster", "gq", "tk", "ml", "cf"}
RESERVED_TLDS = {"example", "test", "invalid", "localhost"}
LURE_KEYWORDS = ["login", "log-in", "signin", "verify", "verification", "secure", "update", "account", "wallet", "kyc", "confirm",
                 "redelivery", "pay", "billing", "support", "helpdesk", "unlock", "validate", "reset", "scholarship", "desk", "portal"]
HOMOGLYPHS = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "$": "s", "@": "a", "|": "l"})


def refang(s: str) -> str:
    s = re.sub(r"(?i)^hxxp", "http", s)
    return s.replace("[.]", ".").replace("(.)", ".").replace("[:]", ":").replace("[://]", "://")


def defang(url: str) -> str:
    """Make a URL non-clickable for display: hxxps://host[.]tld/path"""
    if "://" in url:
        scheme, rest = url.split("://", 1)
        host, sep, path = rest.partition("/")
        scheme = re.sub(r"(?i)^http", "hxxp", scheme)
        return f"{scheme}://{host.replace('.', '[.]')}{sep}{path}"
    return url.replace(".", "[.]")


def registered_domain(host: str) -> tuple[str, str, str]:
    """Return (registered_domain, subdomain, suffix) using a small built-in suffix list."""
    parts = host.lower().strip(".").split(".")
    if len(parts) < 2:
        return host, "", ""
    last2 = ".".join(parts[-2:])
    if last2 in MULTI_PART_SUFFIXES and len(parts) >= 3:
        return ".".join(parts[-3:]), ".".join(parts[:-3]), last2
    return last2, ".".join(parts[:-2]), parts[-1]


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    counts = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def extract_urls(text: str) -> list[str]:
    seen, out = set(), []
    for m in URL_RE.finditer(text or ""):
        u = refang(m.group(1).rstrip(".,;:!?)]"))
        if not re.match(r"(?i)^[a-z]+://", u):
            u = "http://" + u
        if u.lower() not in seen:
            seen.add(u.lower())
            out.append(u)
    covered = " ".join(out).lower()
    for m in BARE_DOMAIN_RE.finditer(text or ""):
        d = refang(m.group(1).rstrip(".,;:!?)]"))
        if d.lower() in covered or len(d) < 5:
            continue
        u = "http://" + d
        if u.lower() not in seen:
            seen.add(u.lower())
            out.append(u)
    return out


def analyze_url(url: str, references: list[dict[str, Any]] | None = None, brand_tokens: list[str] | None = None) -> dict[str, Any]:
    raw = refang(url)
    parts = urlsplit(raw if "://" in raw else "http://" + raw)
    host = (parts.hostname or "").lower()
    reg, sub, suffix = registered_domain(host)
    label = reg.split(".")[0] if reg else ""
    obs: list[dict[str, Any]] = []

    def note(code: str, text: str, weight: float, kind: str = "observed") -> None:
        obs.append({"code": code, "text": text, "weight": weight, "kind": kind})

    is_ip = bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host))
    if is_ip:
        note("ip_host", "Host is a raw IP address rather than a domain name.", 0.25)
    if host.startswith("xn--") or ".xn--" in host:
        note("punycode", "Host uses punycode (internationalised) encoding, which can disguise look-alike characters.", 0.2)
    if any(ord(c) > 127 for c in host):
        note("non_ascii", "Host contains non-ASCII characters.", 0.2)
    if parts.scheme == "http":
        note("no_tls", "URL uses plain HTTP. (HTTPS would not indicate legitimacy either.)", 0.05)
    if "@" in parts.netloc:
        note("userinfo", "URL contains '@', which can hide the real destination host.", 0.25)
    if parts.port:
        note("port", f"URL specifies a non-default port ({parts.port}).", 0.1)
    if reg in SHORTENERS:
        note("shortener", "Link shortener — the real destination is hidden and was not resolved (OMNIS does not follow links).", 0.15)
    if reg in COMMON_SERVICES or host in COMMON_SERVICES:
        note("common_service", "Hosted on a widely used legitimate platform; shared use of this host is weak evidence of any relationship.", 0.0, "derived")
    if suffix in FREQUENTLY_ABUSED_TLDS:
        note("abused_tld", f"The .{suffix} TLD is frequently seen in abuse reports. This alone says nothing about this specific site.", 0.08, "derived")
    if suffix in RESERVED_TLDS:
        note("reserved_tld", f".{suffix} is a reserved documentation TLD — this indicator is synthetic and cannot exist on the public internet.", 0.0, "derived")
    sub_depth = len([p for p in sub.split(".") if p]) if sub else 0
    if sub_depth >= 3:
        note("deep_subdomain", f"Unusually deep subdomain nesting ({sub_depth} levels).", 0.1)
    hyphens = label.count("-")
    if hyphens >= 2:
        note("hyphenated", f"Registered label contains {hyphens} hyphens ('{label}'), a pattern common in throw-away domains.", 0.08, "derived")
    lure = [k for k in LURE_KEYWORDS if k in host or k in (parts.path or "").lower()]
    if lure:
        note("lure_keywords", f"Contains action/lure keywords: {', '.join(lure[:5])}.", min(0.2, 0.05 * len(lure)))
    ent = _entropy(label)
    if ent > 3.6 and len(label) > 12:
        note("high_entropy", f"Domain label looks randomly generated (entropy {ent:.2f}).", 0.1, "derived")

    # brand / reference comparison (offline)
    lookalikes: list[dict[str, Any]] = []
    official_match = None
    for r in references or []:
        for od in r.get("official_domains", []):
            od_reg, _, _ = registered_domain(od.lower())
            if reg == od_reg:
                official_match = {"reference": r["name"], "domain": od}
            else:
                od_label = od_reg.split(".")[0]
                folded = label.translate(HOMOGLYPHS)
                dist = levenshtein(folded, od_label)
                contains = len(od_label) >= 3 and od_label in re.split(r"[-.]", folded)
                if contains or (0 < dist <= 2 and len(od_label) > 4):
                    lookalikes.append({"reference": r["name"], "official_domain": od, "edit_distance": dist,
                                       "reason": "contains the official label as a token" if contains else f"{dist} character edit(s) from the official label"})
    for t in brand_tokens or []:
        tok = re.sub(r"[^a-z0-9]", "", t.lower())
        if len(tok) >= 4 and tok in sub.replace(".", "").replace("-", "") and tok not in reg:
            note("brand_in_subdomain", f"Brand token '{tok}' appears in the subdomain but not the registered domain.", 0.2)
    if official_match:
        note("official_domain", f"Registered domain matches the manually supplied official domain of {official_match['reference']}.", -0.3)
    for lk in lookalikes[:2]:
        note("lookalike", f"Resembles the official domain {lk['official_domain']} of {lk['reference']} ({lk['reason']}) but is a different registered domain.", 0.3)

    return {
        "defanged": defang(raw),
        "scheme": parts.scheme,
        "host": host,
        "registered_domain": reg,
        "subdomain": sub,
        "tld": suffix,
        "path": parts.path or "/",
        "path_depth": len([p for p in (parts.path or "").split("/") if p]),
        "query_params": len([q for q in (parts.query or "").split("&") if q]),
        "length": len(raw),
        "is_ip": is_ip,
        "is_shortener": reg in SHORTENERS,
        "is_common_service": reg in COMMON_SERVICES or host in COMMON_SERVICES,
        "official_match": official_match,
        "lookalikes": lookalikes,
        "observations": obs,
        "structural_risk": round(max(0.0, min(1.0, sum(o["weight"] for o in obs))), 2),
        "reputation": {"available": False, "note": "No external reputation source is configured. OMNIS did not contact this URL."},
    }


def domain_of_email(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower() if "@" in email else ""


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
