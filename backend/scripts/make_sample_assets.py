"""Generates the synthetic evidence files used by the sample investigation.

All organisations, domains and people are fictional. Domains use the reserved `.example` TLD
(RFC 2606) so none can exist on the public internet. Run once; outputs are committed to
app/sample_assets/ so every machine analyses identical files.
"""
from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "app" / "sample_assets"
OUT.mkdir(parents=True, exist_ok=True)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def f(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else FONT, size)


def screenshot() -> None:
    w, h = 720, 1480
    img = Image.new("RGB", (w, h), "#101319")
    d = ImageDraw.Draw(img)
    for y in range(h):  # subtle wallpaper gradient
        c = int(16 + 18 * y / h)
        d.line([(0, y), (w, y)], fill=(c, c + 3, c + 12))
    d.text((40, 28), "9:41", font=f(30, True), fill="#e8eaf0")
    d.text((560, 30), "5G  86%", font=f(26), fill="#e8eaf0")
    d.rounded_rectangle([24, 120, w - 24, 520], radius=36, fill="#f3f4f7")
    d.ellipse([52, 150, 122, 220], fill="#1f3a5f")
    d.text((62, 170), "KVU", font=f(22, True), fill="#c8a951")
    d.text((140, 160), "KVU Portal  •  now", font=f(26), fill="#4a5060")
    d.text((52, 250), "Unusual sign-in detected", font=f(34, True), fill="#111318")
    lines = ["Someone signed in to your student", "account from a new device.", "Confirm your identity within 12 hours", "to avoid account lock:", "kvu-secure-login.example/verify"]
    for i, line in enumerate(lines):
        d.text((52, 305 + i * 40), line, font=f(28, i == 4), fill="#1a1d24" if i < 4 else "#1f4fa8")
    d.rounded_rectangle([24, 560, w - 24, 700], radius=36, fill="#2a2f3a")
    d.text((52, 590), "Messages  •  2h", font=f(24), fill="#a7adbb")
    d.text((52, 630), "Mum: dinner at 8?", font=f(28), fill="#e8eaf0")
    img.save(OUT / "kvu_signin_notification.png", optimize=True)


def poster() -> None:
    w, h = 900, 1250
    img = Image.new("RGB", (w, h), "#ffffff")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 170], fill="#1f3a5f")
    d.text((50, 45), "Kestrel Valley University", font=f(46, True), fill="#c8a951")
    d.text((50, 110), "IT Services", font=f(30), fill="#ffffff")
    d.text((50, 230), "Campus Wi-Fi Upgrade", font=f(54, True), fill="#111318")
    for i, line in enumerate(["All students must re-register their devices", "before 18 November or lose network access.", "Scan the code below and sign in with your", "student portal password."]):
        d.text((50, 330 + i * 46), line, font=f(32), fill="#222631")
    enc = cv2.QRCodeEncoder.create()
    qr = enc.encode("https://kvu-student-verify.example/campus-wifi")
    qr = cv2.resize(qr, (440, 440), interpolation=cv2.INTER_NEAREST)
    q = Image.fromarray(np.uint8(qr)).convert("RGB")
    img.paste(q, (230, 560))
    d.text((300, 1030), "SCAN TO RE-REGISTER", font=f(32, True), fill="#1f3a5f")
    d.text((50, 1160), "Questions? Visit the IT desk, Library Block.", font=f(26), fill="#555a66")
    img.save(OUT / "kvu_wifi_poster.png", optimize=True)


def pdf() -> None:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    c.setFillColorRGB(0.12, 0.23, 0.37)
    c.rect(0, H - 90, W, 90, fill=1, stroke=0)
    c.setFillColorRGB(0.78, 0.66, 0.32)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(40, H - 55, "Kestrel Valley University")
    c.setFillColorRGB(0.1, 0.1, 0.12)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, H - 140, "Scholarship Disbursement 2026 - Finance Office")
    c.setFont("Helvetica", 12)
    body = [
        "Dear Student,",
        "",
        "You have been selected for the KVU Merit Scholarship of Rs 25,000.",
        "To receive the amount, submit your bank details and your student portal",
        "password at https://kvu-scholarship-desk.example/claim before 16 November.",
        "Applications not completed within 48 hours will be cancelled.",
        "",
        "For assistance contact kvu.helpdesk.verify@gmail.com",
        "Reference: SCH-20931",
        "",
        "Regards,",
        "Examination Cell, KVU",
    ]
    for i, line in enumerate(body):
        c.drawString(40, H - 185 - i * 20, line)
    c.save()
    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.add_metadata({"/Producer": "PDFgen Online 3.1", "/Creator": "PDFgen Online", "/Title": "Scholarship Disbursement 2026",
                         "/CreationDate": "D:20261115071200+00'00'", "/ModDate": "D:20261115071200+00'00'"})
    with open(OUT / "kvu_scholarship_notice.pdf", "wb") as fh:
        writer.write(fh)


if __name__ == "__main__":
    screenshot()
    poster()
    pdf()
    print("wrote", sorted(p.name for p in OUT.iterdir()))
