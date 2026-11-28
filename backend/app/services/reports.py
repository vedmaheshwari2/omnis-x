"""ATLAS — intelligence report generation (structured content → HTML and PDF).

Reports only contain what is in the investigation record: no invented evidence, sources or certainty.
"""
from __future__ import annotations

import html
import io
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as M
from ..clock import now
from ..engine import impact
from ..engine.common import CONFIDENCE_NOTE, SEVERITY_LEVELS, ref
from . import chronos, pipeline

KEY_EVENTS = {"incident_submitted", "evidence_added", "relationship_proposed", "relationship_rejected", "contradiction_discovered", "human_review", "hypothesis_revised", "report_generated"}


def generate(db: Session, investigation_id: str) -> M.Report:
    inv = db.get(M.Investigation, investigation_id)
    if inv is None:
        raise KeyError(investigation_id)
    content = build_content(db, inv)
    rpt = M.Report(id=M.next_id(db, "RPT"), investigation_id=inv.id, title=f"Intelligence Report — {inv.title}", content=content,
                   is_synthetic=pipeline.is_synthetic() or inv.is_synthetic, created_at=now())
    db.add(rpt)
    db.flush()
    pipeline.event(db, "report_generated", f"Report {rpt.id} generated", actor="ATLAS", investigation_id=inv.id,
                   description=f"{len(content['sections'])} sections; state as of {rpt.created_at:%d %b %Y %H:%M} UTC.",
                   why="A report freezes what was known — and not known — at a point in time.", refs=[ref("report", rpt.id)])
    return rpt


def build_content(db: Session, inv: M.Investigation) -> dict[str, Any]:
    incs = inv.incidents
    ids = {i.id for i in incs}
    rels = [r for r in db.scalars(select(M.Relationship)) if r.source_id in ids or r.target_id in ids]
    hyps = [h for h in db.scalars(select(M.Hypothesis)) if set(h.incident_ids) & ids and h.status != "superseded"]
    cons = [c for c in db.scalars(select(M.Contradiction)) if set(c.incident_ids) & ids]
    gaps = sorted([g for g in db.scalars(select(M.EvidenceGap)) if set(g.incident_ids) & ids], key=lambda g: -g.priority_score)
    reviews = [r for r in db.scalars(select(M.Review).order_by(M.Review.created_at)) if r.target_id in {h.id for h in hyps} | {r.id for r in rels} | {c.id for c in cons} | {g.id for g in gaps}]
    evs = chronos.events(db, inv.id)
    camp = max([h for h in hyps if h.kind == "campaign"], key=lambda h: h.confidence_score, default=None)
    main = camp or max(hyps, key=lambda h: h.confidence_score, default=None)
    sev_counts = Counter(i.severity for i in incs)
    conf_counts = Counter(i.confidence_level for i in incs)
    ind_rows: dict[str, dict[str, Any]] = {}
    for i in incs:
        for ind in i.indicators:
            k = f"{ind.type}:{ind.normalized}"
            row = ind_rows.setdefault(k, {"type": ind.type, "value": ind.value, "incidents": []})
            if i.id not in row["incidents"]:
                row["incidents"].append(i.id)
    top = max(incs, key=lambda i: SEVERITY_LEVELS[::-1].index(i.severity) if i.severity in SEVERITY_LEVELS else 0, default=None)
    sim = None
    if top and top.analysis:
        sim = impact.simulate(top.analysis.get("category", ""), top.analysis.get("lingua", {}).get("sensitive_requests", []), top.severity, top.confidence_score,
                              top.analysis.get("related_count", 0), [ref("incident", top.id)], top.impact_assumptions or {"audience": "students"})
    checks: dict[str, Counter] = {}
    for i in incs:
        for c in (i.analysis or {}).get("completeness", {}).get("checks", []):
            if c["applicable"]:
                checks.setdefault(c["label"], Counter())[c["status"]] += 1
    alts = []
    seen = set()
    for h in hyps:
        for a in h.stages.get("alternatives", []):
            if a["explanation"] not in seen:
                seen.add(a["explanation"])
                alts.append({**a, "hypothesis": h.id})
    actions = []
    for i in incs:
        for a in (i.analysis or {}).get("recommended_actions", []):
            if a not in actions:
                actions.append(a)
    for g in gaps[:5]:
        if g.status == "open" and g.next_safe_step not in actions:
            actions.append(g.next_safe_step)
    limitations = [
        "Confidence levels are formula-based ordinal assessments, not calibrated probabilities.",
        "No external reputation, WHOIS/RDAP or passive-DNS data was consulted; OMNIS never contacts suspicious URLs.",
        "Relationships are hypotheses unless verified by a human with independent evidence.",
        "Analysis is limited to the evidence submitted; reporters may have omitted context.",
    ]
    ai = pipeline.llm.status()
    if not ai["configured"]:
        limitations.append("No AI provider was configured: all findings come from deterministic local engines.")
    if any(i.is_synthetic for i in incs):
        limitations.insert(0, "SYNTHETIC DATA: this report describes a fictional sample investigation.")
    low_ocr = [e.id for i in incs for e in i.evidence if (e.meta or {}).get("ocr", {}).get("available") and (e.meta or {}).get("ocr", {}).get("confidence", 1) < 0.7]
    if low_ocr:
        limitations.append(f"OCR confidence was below 70% for {', '.join(low_ocr)}; extracted text may contain errors.")

    sections = [
        {"key": "title", "title": "1. Investigation title", "body": inv.title, "meta": {"id": inv.id, "status": inv.status, "synthetic": inv.is_synthetic}},
        {"key": "executive_summary", "title": "2. Executive summary", "body": inv.conclusion,
         "bullets": [f"{len(incs)} incident(s), {len(rels)} possible relationship(s) ({sum(1 for r in rels if r.nature == 'observed')} directly observed), {len(cons)} contradiction(s), {sum(1 for g in gaps if g.status == 'open')} open evidence gap(s).",
                     f"Threat severity: {inv.severity}. Evidence confidence: {inv.confidence_level.replace('_', ' ')}. Investigation completeness: {inv.completeness_level.replace('_', ' ')}. These are separate measures.",
                     "This assessment is not a final determination; see limitations and human review status."]},
        {"key": "incident_overview", "title": "3. Incident overview", "table": {"columns": ["ID", "Title", "Source", "Observed", "Assessed as", "Severity", "Confidence", "Completeness"],
         "rows": [[i.id, i.title, i.source_type, i.observed_at.strftime("%d %b %H:%M") if i.observed_at else "unknown", (i.detected_category or "").replace("_", " "), i.severity, i.confidence_level.replace("_", " "), i.completeness_level.replace("_", " ")] for i in incs]},
         "chart": {"title": "Incidents by severity", "data": [[s, sev_counts.get(s, 0)] for s in SEVERITY_LEVELS]}},
        {"key": "timeline", "title": "4. Timeline", "table": {"columns": ["Time (UTC)", "Actor", "Event"], "rows": [[e["at"][:16].replace("T", " "), e["actor"], e["title"]] for e in evs if e["type"] in KEY_EVENTS][:60]}},
        {"key": "evidence", "title": "5. Evidence examined", "table": {"columns": ["Evidence", "Incident", "Kind", "File", "SHA-256 (prefix)"],
         "rows": [[e.id, i.id, e.kind, e.filename or "(text)", e.sha256[:16]] for i in incs for e in i.evidence]}},
        {"key": "dna", "title": "6. Incident DNA", "table": {"columns": ["Incident", "Language", "Type", "Urgency", "Claimed identity", "Domains", "Unknown attributes"],
         "rows": [[i.id, i.dna.fingerprint["language"]["primary"], i.dna.fingerprint["communication"]["type"].replace("_", " "), i.dna.fingerprint["urgency"]["level"],
                   i.dna.fingerprint["claimed_identity"]["type"].replace("_", " "), ", ".join(i.dna.fingerprint["url"]["registered_domains"]) or "—", str(len(i.dna.unknowns))] for i in incs if i.dna]}},
        {"key": "indicators", "title": "7. Extracted indicators", "body": "URLs and domains are defanged. Phone numbers and free-mail addresses are stored only as salted hashes.",
         "table": {"columns": ["Type", "Value", "Seen in"], "rows": [[r["type"], r["value"], ", ".join(r["incidents"])] for r in sorted(ind_rows.values(), key=lambda r: -len(r["incidents"]))]}},
        {"key": "relationships", "title": "8. Possible relationships", "table": {"columns": ["ID", "Incidents", "Nature", "Basis", "Confidence", "Status"],
         "rows": [[r.id, f"{r.source_id} – {r.target_id}", r.nature, r.rel_type.replace("_", " "), r.confidence_level.replace("_", " "), r.verification_status.replace("_", " ")] for r in rels]}},
        {"key": "relationship_evidence", "title": "9. Relationship evidence", "items": [{"title": f"{r.id}: {r.source_id} – {r.target_id}", "body": r.explanation,
         "bullets": [s["text"] for s in r.supporting][:6]} for r in rels]},
        {"key": "supporting", "title": "10. Supporting evidence", "body": (f"For {main.id}: {main.statement}" if main else "No hypothesis recorded."),
         "bullets": [s["text"] for s in (main.stages.get("supporting", []) if main else [])][:10]},
        {"key": "contradicting", "title": "11. Contradicting evidence", "table": {"columns": ["ID", "Type", "Claim A", "Claim B", "Status"],
         "rows": [[c.id, c.ctype.replace("_", " "), c.claim_a.get("text", ""), c.claim_b.get("text", ""), c.status.replace("_", " ")] for c in cons]}},
        {"key": "alternatives", "title": "12. Alternative explanations", "table": {"columns": ["Explanation", "Plausibility", "Hypothesis"], "rows": [[a["explanation"], a["plausibility"], a["hypothesis"]] for a in alts]}},
        {"key": "missing", "title": "13. Missing evidence", "table": {"columns": ["Priority", "Gap", "Why it matters", "Status"], "rows": [[g.priority, g.title, g.why_it_matters, g.status] for g in gaps][:25]}},
        {"key": "severity", "title": "14. Threat severity", "body": f"Highest assessed severity: {inv.severity}. Severity describes how serious the threat could be — not how certain the assessment is.",
         "bullets": [f"{i.id} ({i.severity}): " + "; ".join((i.analysis or {}).get("severity", {}).get("drivers", [])[:3]) for i in incs]},
        {"key": "confidence", "title": "15. Evidence confidence", "body": f"Overall: {inv.confidence_level.replace('_', ' ')}. {CONFIDENCE_NOTE}",
         "chart": {"title": "Incidents by confidence", "data": [[c.replace("_", " "), conf_counts.get(c, 0)] for c in ["very_low", "low", "moderate", "high", "very_high"]]},
         "bullets": [f"{main.id} factors: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in main.stages.get("confidence", {}).get("factors", {}).items() if not isinstance(v, list))] if main else []},
        {"key": "completeness", "title": "16. Investigation completeness", "body": f"Overall: {inv.completeness_level.replace('_', ' ')} ({inv.completeness_score:.0%} of applicable checks).",
         "table": {"columns": ["Check", "Done", "Partial", "Missing / unavailable"], "rows": [[k, str(v.get("done", 0)), str(v.get("partial", 0)), str(v.get("missing", 0) + v.get("unavailable", 0))] for k, v in checks.items()]}},
        {"key": "impact", "title": "17. Potential impact", "body": (sim["disclaimer"] if sim else "Not assessed."),
         "bullets": [f"{s['title']} ({s['status']}): " + ", ".join(f"{d} {v['level']}" for d, v in s["dimensions"].items()) for s in (sim["scenarios"] if sim else [])]},
        {"key": "review", "title": "18. Human review status", "table": {"columns": ["When", "Target", "Decision", "Reasoning"],
         "rows": [[r.created_at.strftime("%d %b %H:%M"), r.target_id, r.decision, r.reasoning] for r in reviews]},
         "bullets": [f"{h.id}: review {h.review_status}" for h in hyps if h.kind != "classification"]},
        {"key": "next_steps", "title": "19. Recommended safe next steps", "bullets": actions[:12]},
        {"key": "limitations", "title": "20. Limitations", "bullets": limitations},
        {"key": "sources", "title": "21. Sources", "body": "All sources are internal evidence items listed in section 5 and manually supplied reference identities. No external sources were consulted.",
         "bullets": [f"Reference identity {r.id}: {r.name} — {r.source_note}" for r in db.scalars(select(M.ReferenceIdentity))]},
        {"key": "appendix", "title": "22. Appendix — hypotheses and their evolution", "items": [{"title": f"{h.id} ({h.kind}) — {h.confidence_level.replace('_', ' ')}", "body": h.conclusion,
         "bullets": [f"{x['at'][:16].replace('T', ' ')} · {x['stage']} · {x['level'].replace('_', ' ')} — {x['reason']}" for x in h.history]} for h in hyps]},
    ]
    return {"investigation_id": inv.id, "generated_at": now().isoformat(), "synthetic": inv.is_synthetic, "measures": {
        "severity": inv.severity, "confidence": inv.confidence_level, "completeness": inv.completeness_level, "completeness_score": inv.completeness_score},
        "sections": sections}


# ------------------------------------------------------------------ HTML
CSS = """
body{font-family:'IBM Plex Sans',Segoe UI,Helvetica,Arial,sans-serif;color:#141a24;max-width:980px;margin:32px auto;padding:0 32px;line-height:1.5;font-size:13.5px}
header{border-bottom:3px solid #0e7490;padding-bottom:14px;margin-bottom:24px}
.brand{font-size:11px;letter-spacing:.22em;color:#0e7490;font-weight:700}
h1{font-size:24px;margin:6px 0}h2{font-size:15px;margin:28px 0 8px;color:#0b3b4a;border-bottom:1px solid #d6dde6;padding-bottom:4px}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:12px}th{background:#eef3f7;text-align:left}th,td{border:1px solid #d6dde6;padding:5px 7px;vertical-align:top}
.measures{display:flex;gap:12px;margin:12px 0}.m{flex:1;border:1px solid #d6dde6;border-radius:6px;padding:10px}.m b{display:block;font-size:16px;text-transform:capitalize}
.m span{font-size:10px;letter-spacing:.1em;color:#5b6b82;text-transform:uppercase}.synthetic{background:#fff4d6;border:1px solid #e7c35a;padding:8px 12px;border-radius:6px;font-weight:600}
.item{border-left:3px solid #0e7490;padding:4px 12px;margin:10px 0}.muted{color:#5b6b82;font-size:11.5px}
@media print{body{margin:0}h2{break-after:avoid}table{break-inside:auto}}
"""


def _e(s: Any) -> str:
    return html.escape(str(s if s is not None else ""))


def _bar_svg(data: list[list[Any]]) -> str:
    mx = max([d[1] for d in data] + [1])
    rows = []
    for i, (label, v) in enumerate(data):
        w = int(320 * v / mx)
        rows.append(f'<text x="0" y="{i * 22 + 14}" font-size="11">{_e(label)}</text><rect x="110" y="{i * 22 + 3}" width="{w}" height="14" fill="#0e7490" rx="2"/>'
                    f'<text x="{116 + w}" y="{i * 22 + 14}" font-size="11">{v}</text>')
    return f'<svg width="480" height="{len(data) * 22 + 4}" role="img">{"".join(rows)}</svg>'


def render_html(rpt: M.Report) -> str:
    c = rpt.content
    m = c["measures"]
    parts = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{_e(rpt.title)}</title><style>{CSS}</style></head><body>",
             f"<header><div class='brand'>OMNIS X · INTELLIGENCE REPORT · {_e(rpt.id)}</div><h1>{_e(rpt.title)}</h1>"
             f"<div class='muted'>Generated {_e(rpt.created_at.strftime('%d %b %Y %H:%M'))} UTC · Investigation {_e(c['investigation_id'])}</div></header>"]
    if c.get("synthetic"):
        parts.append("<p class='synthetic'>SYNTHETIC DEMO DATA — fictional organisations, people and domains.</p>")
    parts.append("<div class='measures'>" + "".join(f"<div class='m'><span>{k}</span><b>{_e(str(v).replace('_', ' '))}</b></div>" for k, v in
                                                     [("Threat severity", m["severity"]), ("Evidence confidence", m["confidence"]), ("Investigation completeness", m["completeness"])]) + "</div>")
    for s in c["sections"]:
        if s["key"] == "title":
            continue
        parts.append(f"<h2>{_e(s['title'])}</h2>")
        if s.get("body"):
            parts.append(f"<p>{_e(s['body'])}</p>")
        if s.get("chart"):
            parts.append(f"<div class='muted'>{_e(s['chart']['title'])}</div>" + _bar_svg(s["chart"]["data"]))
        if s.get("bullets"):
            parts.append("<ul>" + "".join(f"<li>{_e(b)}</li>" for b in s["bullets"]) + "</ul>")
        if s.get("table"):
            t = s["table"]
            if t["rows"]:
                parts.append("<table><thead><tr>" + "".join(f"<th>{_e(h)}</th>" for h in t["columns"]) + "</tr></thead><tbody>" +
                             "".join("<tr>" + "".join(f"<td>{_e(x)}</td>" for x in r) + "</tr>" for r in t["rows"]) + "</tbody></table>")
            else:
                parts.append("<p class='muted'>None recorded.</p>")
        for it in s.get("items", []):
            parts.append(f"<div class='item'><b>{_e(it['title'])}</b><p>{_e(it.get('body', ''))}</p>" + ("<ul>" + "".join(f"<li>{_e(b)}</li>" for b in it.get("bullets", [])) + "</ul>" if it.get("bullets") else "") + "</div>")
    parts.append("<p class='muted'>Generated by OMNIS X. Intelligence without evidence is speculation. Conclusions without uncertainty are dangerous.</p></body></html>")
    return "".join(parts)


# ------------------------------------------------------------------ PDF
_FONT = None


def _font() -> tuple[str, str]:
    global _FONT
    if _FONT:
        return _FONT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    candidates = [("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                  ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"), ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf")]
    for reg, bold in candidates:
        if Path(reg).exists():
            try:
                pdfmetrics.registerFont(TTFont("OmnisSans", reg))
                pdfmetrics.registerFont(TTFont("OmnisSans-Bold", bold))
                _FONT = ("OmnisSans", "OmnisSans-Bold")
                return _FONT
            except Exception:
                pass
    _FONT = ("Helvetica", "Helvetica-Bold")
    return _FONT


def _safe(s: Any, unicode_ok: bool) -> str:
    t = str(s if s is not None else "")
    if not unicode_ok:
        t = t.replace("↔", "<->").replace("→", "->").replace("–", "-").replace("—", "-").replace("•", "*").replace("“", '"').replace("”", '"').replace("’", "'")
        t = t.encode("latin-1", "replace").decode("latin-1")
    return html.escape(t)


def render_pdf(rpt: M.Report) -> bytes:
    from reportlab.graphics.charts.barcharts import HorizontalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    reg, bold = _font()
    uni = reg != "Helvetica"
    S = lambda x: _safe(x, uni)  # noqa: E731
    st = {
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=17, leading=21, spaceAfter=4, textColor=colors.HexColor("#0b2a36")),
        "brand": ParagraphStyle("brand", fontName=bold, fontSize=8, textColor=colors.HexColor("#0e7490")),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=11.5, leading=15, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#0b3b4a")),
        "p": ParagraphStyle("p", fontName=reg, fontSize=9, leading=12.5),
        "small": ParagraphStyle("small", fontName=reg, fontSize=7.5, leading=10),
        "cell": ParagraphStyle("cell", fontName=reg, fontSize=7.5, leading=9.5),
        "warn": ParagraphStyle("warn", fontName=bold, fontSize=9, backColor=colors.HexColor("#fff4d6"), borderPadding=5, spaceAfter=8),
    }
    c = rpt.content
    m = c["measures"]
    flow: list[Any] = [Paragraph(f"OMNIS X · INTELLIGENCE REPORT · {S(rpt.id)}", st["brand"]), Paragraph(S(rpt.title), st["h1"]),
                       Paragraph(f"Generated {S(rpt.created_at.strftime('%d %b %Y %H:%M'))} UTC · Investigation {S(c['investigation_id'])}", st["small"]), Spacer(1, 6)]
    if c.get("synthetic"):
        flow.append(Paragraph("SYNTHETIC DEMO DATA — fictional organisations, people and domains.", st["warn"]))
    mt = Table([[Paragraph(f"<b>{S(k)}</b><br/>{S(str(v).replace('_', ' ').title())}", st["p"]) for k, v in
                 [("THREAT SEVERITY", m["severity"]), ("EVIDENCE CONFIDENCE", m["confidence"]), ("INVESTIGATION COMPLETENESS", m["completeness"])]]],
               colWidths=[58 * mm] * 3)
    mt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#c9d3df")), ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#c9d3df")),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f7fa")), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    flow += [mt, Spacer(1, 4)]
    width = A4[0] - 30 * mm
    for s in c["sections"]:
        if s["key"] == "title":
            continue
        flow.append(Paragraph(S(s["title"]), st["h2"]))
        if s.get("body"):
            flow.append(Paragraph(S(s["body"]), st["p"]))
        if s.get("chart") and any(d[1] for d in s["chart"]["data"]):
            data = s["chart"]["data"]
            d = Drawing(width, 16 * len(data) + 20)
            ch = HorizontalBarChart()
            ch.x, ch.y, ch.width, ch.height = 80, 10, width - 120, 16 * len(data)
            ch.data = [[v for _, v in data][::-1]]
            ch.categoryAxis.categoryNames = [str(k) for k, _ in data][::-1]
            ch.categoryAxis.labels.fontName = reg
            ch.categoryAxis.labels.fontSize = 7
            ch.valueAxis.labels.fontSize = 7
            ch.valueAxis.valueMin = 0
            ch.bars[0].fillColor = colors.HexColor("#0e7490")
            d.add(ch)
            flow.append(d)
        if s.get("bullets"):
            flow.append(ListFlowable([ListItem(Paragraph(S(b), st["p"]), leftIndent=10) for b in s["bullets"]], bulletType="bullet", start="•" if uni else "-", leftIndent=12))
        if s.get("table"):
            t = s["table"]
            if t["rows"]:
                data = [[Paragraph(f"<b>{S(h)}</b>", st["cell"]) for h in t["columns"]]] + [[Paragraph(S(x), st["cell"]) for x in r] for r in t["rows"]]
                tbl = Table(data, repeatRows=1, colWidths=[width / len(t["columns"])] * len(t["columns"]))
                tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d3df")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eff5")),
                                         ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                flow.append(tbl)
            else:
                flow.append(Paragraph("None recorded.", st["small"]))
        for it in s.get("items", []):
            flow.append(Paragraph(f"<b>{S(it['title'])}</b>", st["p"]))
            if it.get("body"):
                flow.append(Paragraph(S(it["body"]), st["p"]))
            for b in it.get("bullets", []):
                flow.append(Paragraph(("• " if uni else "- ") + S(b), st["small"]))
            flow.append(Spacer(1, 4))
    buf = io.BytesIO()

    def footer(canvas, doc):  # noqa: ANN001
        canvas.saveState()
        canvas.setFont(reg, 7)
        canvas.setFillColor(colors.HexColor("#5b6b82"))
        canvas.drawString(15 * mm, 10 * mm, f"OMNIS X · {rpt.id}" + (" · SYNTHETIC DEMO DATA" if c.get("synthetic") else "") + "  ·  Not a final determination.")
        canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=18 * mm, title=rpt.title, author="OMNIS X").build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
