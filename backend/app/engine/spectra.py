"""SPECTRA — evidence ingestion for images, screenshots, QR codes, PDFs and emails.

Safety: uploads are validated by magic bytes, never executed, never rendered as HTML. Images are
re-encoded (metadata stripped) before being stored. PDFs are parsed as data; active content such as
JavaScript is *detected and reported*, never run.
"""
from __future__ import annotations

import email
import email.policy
import os
import email.utils
import io
import re
from datetime import datetime, timezone
from typing import Any

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard

ALLOWED = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "application/pdf": (b"%PDF-",),
}
TEXT_EXTS = {".txt", ".eml", ".log", ".csv"}


class UploadRejected(ValueError):
    pass


def sniff(data: bytes, filename: str) -> str:
    for mime, sigs in ALLOWED.items():
        if any(data.startswith(s) for s in sigs):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext in TEXT_EXTS and b"\x00" not in data[:4096]:
        try:
            data.decode("utf-8")
            return "message/rfc822" if ext == ".eml" else "text/plain"
        except UnicodeDecodeError:
            pass
    raise UploadRejected(f"Unsupported or unrecognised file type for '{safe_filename(filename)}'. Allowed: PNG, JPEG, GIF, WEBP, PDF, TXT, EML.")


def safe_filename(name: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^\w.\- ()]", "_", base).strip(" .")
    return base[:120] or "evidence"


# ---------------------------------------------------------------- images
def dhash(img: Image.Image, size: int = 8) -> str:
    g = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:0{size * size // 4}x}"


def hamming(a: str, b: str) -> int:
    if not a or not b or len(a) != len(b):
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def palette(img: Image.Image, n: int = 5) -> list[str]:
    small = img.convert("RGB").resize((96, 96))
    q = small.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)
    out = []
    for _, idx in counts[:n]:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        out.append(f"#{r:02x}{g:02x}{b:02x}")
    return out


_TESS: dict[str, Any] | None = None
_TESS_PATHS = [r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
               os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
               "/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/usr/bin/tesseract"]


def tesseract_status() -> dict[str, Any]:
    """Locate Tesseract (also in default Windows/macOS install folders that are often not on PATH) and pick
    OCR languages that are actually installed — Hindi is used only when its language pack exists."""
    global _TESS
    if _TESS is not None:
        return _TESS
    try:
        import shutil
        import pytesseract
    except Exception:
        _TESS = {"available": False, "note": "pytesseract is not installed (optional package)."}
        return _TESS
    try:
        if not shutil.which("tesseract"):
            for cand in _TESS_PATHS:
                if cand and os.path.exists(cand):
                    pytesseract.pytesseract.tesseract_cmd = cand
                    break
        version = str(pytesseract.get_tesseract_version())
        try:
            langs = set(pytesseract.get_languages(config=""))
        except Exception:
            langs = {"eng"}
        lang = "eng+hin" if {"eng", "hin"} <= langs else "eng" if "eng" in langs else (sorted(langs)[0] if langs else None)
        _TESS = {"available": bool(lang), "version": version, "lang": lang, "languages": sorted(langs)[:20],
                 "note": None if "hin" in langs else "Hindi language pack not installed; OCR runs in English only."}
    except Exception as exc:
        _TESS = {"available": False, "note": f"Tesseract OCR not found ({type(exc).__name__}). Install it to read text inside images."}
    return _TESS


def _ocr(img: Image.Image) -> dict[str, Any]:
    st = tesseract_status()
    if not st["available"]:
        return {"available": False, "text": "", "note": st.get("note") or "OCR unavailable"}
    import pytesseract
    lang = st["lang"]
    try:
        g = ImageOps.grayscale(img)
        if g.width < 1000:
            factor = 1000 / g.width
            g = g.resize((int(g.width * factor), int(g.height * factor)))
        # many fake notifications are light text on dark UI — OCR both polarities and keep the better one
        best = {"text": "", "confidence": 0.0}
        for candidate in (g, ImageOps.invert(g)):
            data = pytesseract.image_to_data(candidate, lang=lang, timeout=25, output_type=pytesseract.Output.DICT)
            words = [(w, float(c)) for w, c in zip(data["text"], data["conf"]) if w.strip() and float(c) >= 0]
            conf = sum(c for _, c in words) / len(words) if words else 0.0
            if conf * len(words) > best["confidence"] * max(1, len(best["text"].split())):
                text = pytesseract.image_to_string(candidate, lang=lang, timeout=25)
                best = {"text": re.sub(r"[ \t]+", " ", text).strip(), "confidence": round(conf / 100, 2)}
        return {"available": True, **best}
    except Exception as exc:  # tesseract missing / timeout
        return {"available": False, "text": "", "note": f"OCR unavailable: {type(exc).__name__}"}


def qr_status() -> dict[str, Any]:
    try:
        import zxingcpp  # noqa: F401
        return {"available": True, "engine": "zxing-cpp"}
    except Exception:
        pass
    try:
        import cv2  # noqa: F401
        return {"available": True, "engine": "opencv"}
    except Exception:
        return {"available": False, "note": "Neither zxing-cpp nor OpenCV is installed; QR codes cannot be decoded."}


def _qr(img: Image.Image) -> list[str]:
    out: list[str] = []
    try:
        import zxingcpp
        for res in zxingcpp.read_barcodes(img):
            if getattr(res, "text", None):
                out.append(res.text)
        if out:
            return list(dict.fromkeys(out))
    except Exception:
        pass
    try:
        import cv2
        import numpy as np
    except Exception:  # pragma: no cover
        return out
    arr = np.array(img.convert("RGB"))[:, :, ::-1]
    det = cv2.QRCodeDetector()
    try:
        ok, decoded, _, _ = det.detectAndDecodeMulti(arr)
        if ok:
            out.extend(d for d in decoded if d)
        if not out:
            val, _, _ = det.detectAndDecode(arr)
            if val:
                out.append(val)
    except Exception:
        pass
    return list(dict.fromkeys(out))


def process_image(data: bytes) -> dict[str, Any]:
    steps = []
    try:
        Image.open(io.BytesIO(data)).verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise UploadRejected(f"Image could not be decoded safely: {type(exc).__name__}")
    exif = img.getexif()
    has_gps = bool(exif and exif.get(0x8825))
    meta: dict[str, Any] = {"width": img.width, "height": img.height, "format": img.format, "mode": img.mode,
                            "exif_present": bool(exif), "gps_present": has_gps}
    img = ImageOps.exif_transpose(img).convert("RGB")
    ratio = img.height / max(1, img.width)
    meta["layout"] = "mobile screenshot (portrait)" if ratio > 1.6 else "portrait document/poster" if ratio > 1.15 else "landscape / desktop" if ratio < 0.8 else "square"
    pal = palette(img)
    _g = ImageOps.grayscale(img.resize((64, 64)))
    lum = sum(_g.get_flattened_data() if hasattr(_g, "get_flattened_data") else _g.getdata()) / 4096
    meta["palette"] = pal
    meta["brightness"] = round(lum / 255, 2)
    meta["ui_theme"] = "dark" if lum < 90 else "light" if lum > 170 else "mixed"
    steps.append({"stage": "image_decode", "status": "done", "detail": f"{img.width}×{img.height} {meta['format']}; metadata {'present' if meta['exif_present'] else 'absent'}" + ("; GPS metadata stripped" if has_gps else "")})
    ph = dhash(img)
    steps.append({"stage": "visual_fingerprint", "status": "done", "detail": f"Perceptual hash {ph}; dominant colours {', '.join(pal[:3])}"})
    ocr = _ocr(img)
    meta["ocr"] = {k: v for k, v in ocr.items() if k != "text"}
    steps.append({"stage": "ocr", "status": "done" if ocr.get("available") else "unavailable",
                  "detail": (f"Extracted {len(ocr['text'])} characters (mean word confidence {ocr.get('confidence', 0):.0%})" if ocr.get("available") else ocr.get("note", "OCR unavailable"))})
    qr = _qr(img)
    meta["qr_payloads"] = qr
    steps.append({"stage": "qr_decode", "status": "done", "detail": f"Decoded {len(qr)} QR payload(s)" if qr else "No QR code detected"})
    clean = io.BytesIO()
    img.save(clean, format="PNG")  # re-encoded, metadata-free copy is what gets stored
    text = ocr.get("text", "")
    if qr:
        text = (text + "\n" + "\n".join(f"[QR payload] {q}" for q in qr)).strip()
    return {"text": text, "meta": meta, "perceptual_hash": ph, "steps": steps, "sanitized": clean.getvalue(), "stored_mime": "image/png"}


# ---------------------------------------------------------------- pdf
def parse_pdf_date(v: str | None) -> datetime | None:
    if not v:
        return None
    m = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?", str(v))
    if not m:
        return None
    parts = [int(p) if p else d for p, d in zip(m.groups(), (0, 1, 1, 0, 0, 0))]
    try:
        return datetime(*parts)
    except ValueError:
        return None


def process_pdf(data: bytes) -> dict[str, Any]:
    from pypdf import PdfReader

    steps = []
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise UploadRejected(f"PDF could not be parsed safely: {type(exc).__name__}")
    if reader.is_encrypted:
        raise UploadRejected("Encrypted PDFs are not accepted.")
    pages = len(reader.pages)
    texts = []
    links: list[str] = []
    for p in reader.pages[:25]:
        try:
            texts.append(p.extract_text() or "")
        except Exception:
            texts.append("")
        for a in (p.get("/Annots") or []):
            try:
                obj = a.get_object()
                uri = obj.get("/A", {}).get("/URI")
                if uri:
                    links.append(str(uri))
            except Exception:
                pass
    info = reader.metadata or {}
    created = parse_pdf_date(info.get("/CreationDate"))
    modified = parse_pdf_date(info.get("/ModDate"))
    active = [k for k in (b"/JavaScript", b"/JS", b"/OpenAction", b"/Launch", b"/EmbeddedFile", b"/AA") if k in data]
    meta = {
        "pages": pages, "producer": str(info.get("/Producer") or ""), "creator_tool": str(info.get("/Creator") or ""),
        "author_present": bool(info.get("/Author")), "title": str(info.get("/Title") or ""),
        "created": created.isoformat() if created else None, "modified": modified.isoformat() if modified else None,
        "active_content_markers": [a.decode() for a in active], "link_annotations": links[:20],
    }
    steps.append({"stage": "pdf_parse", "status": "done", "detail": f"{pages} page(s); producer '{meta['producer'] or 'unknown'}'; created {meta['created'] or 'unknown'}"})
    if active:
        steps.append({"stage": "active_content", "status": "flagged", "detail": f"Active-content markers present ({', '.join(meta['active_content_markers'])}). Not executed."})
    text = "\n".join(texts).strip()
    if len(text) < 20:
        try:
            import pypdfium2 as pdfium
            page = pdfium.PdfDocument(data)[0]
            img = page.render(scale=2).to_pil()
            ocr = _ocr(img)
            text = ocr.get("text", "")
            steps.append({"stage": "ocr", "status": "done" if ocr.get("available") else "unavailable", "detail": f"Scanned PDF: OCR extracted {len(text)} characters"})
        except Exception as exc:
            steps.append({"stage": "ocr", "status": "unavailable", "detail": f"Scanned PDF and OCR failed: {type(exc).__name__}"})
    else:
        steps.append({"stage": "text_extraction", "status": "done", "detail": f"Extracted {len(text)} characters of embedded text"})
    if links:
        text += "\n" + "\n".join(f"[PDF link] {l}" for l in links)
    return {"text": text, "meta": meta, "perceptual_hash": "", "steps": steps}


# ---------------------------------------------------------------- email
HEADER_HINT = re.compile(r"(?im)^(from|subject|to|reply-to|date|return-path|received):\s")
AUTH_RE = re.compile(r"(?i)\b(spf|dkim|dmarc)=(\w+)")


def looks_like_email(text: str) -> bool:
    return len(HEADER_HINT.findall(text[:3000])) >= 2


def process_email(raw: str) -> dict[str, Any]:
    msg = email.message_from_string(raw, policy=email.policy.default)
    def h(name: str) -> str:
        v = msg.get(name)
        return str(v) if v else ""
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                body = part.get_content()
                break
        if not body:
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    body = re.sub(r"<[^>]+>", " ", part.get_content())
                    break
    else:
        try:
            body = msg.get_content()
        except Exception:
            body = msg.get_payload() or ""
    from_addr = re.findall(r"[\w.+-]+@[\w.-]+", h("From"))
    reply_to = re.findall(r"[\w.+-]+@[\w.-]+", h("Reply-To"))
    return_path = re.findall(r"[\w.+-]+@[\w.-]+", h("Return-Path"))
    display = re.sub(r"<[^>]*>", "", h("From")).strip(' "')
    date = None
    try:
        dt = email.utils.parsedate_to_datetime(h("Date")) if h("Date") else None
        if dt:
            date = dt.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
    except Exception:
        pass
    auth = {k.lower(): v.lower() for k, v in AUTH_RE.findall(h("Authentication-Results"))}
    meta = {
        "from_display": display, "from_address": from_addr[0] if from_addr else "", "reply_to": reply_to[0] if reply_to else "",
        "return_path": return_path[0] if return_path else "", "subject": h("Subject"), "date": date,
        "received_hops": len(msg.get_all("Received") or []), "authentication": auth,
        "headers_complete": bool(msg.get_all("Received")) and bool(h("Authentication-Results")),
    }
    steps = [{"stage": "email_parse", "status": "done",
              "detail": f"From '{display}', subject '{meta['subject'][:60]}'; {meta['received_hops']} Received hop(s); authentication results {'present' if auth else 'absent'}"}]
    text = "\n".join(filter(None, [f"From: {h('From')}", f"Reply-To: {h('Reply-To')}" if reply_to else "", f"Subject: {h('Subject')}", "", str(body).strip()]))
    return {"text": text, "meta": meta, "perceptual_hash": "", "steps": steps}
