"""
insights/api/views/financial_report.py

GET /api/v1/insights/financial/<analysis_id>/report/

Returns a professional bank-grade PDF credit assessment report.

Built with WeasyPrint (HTML/CSS + inline SVG) — already a project dependency
(used by invoicing/utils/generate_invoice_pdf.py). Vector shapes (the gauge,
avatar placeholder) are true SVG, not hand-plotted reportlab canvas paths, so
they anti-alias properly and can use gradients/shadows like the rest of the
app's design instead of looking like a crude custom-drawn chart.
"""
import base64
import datetime
import html as html_lib
import logging
import math
import re
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.exceptions import NotFound
from weasyprint import HTML

from lendpoint.common.permissions.base import IsAuthenticated
from insights.models import FinancialAnalysis
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.report")


def _esc(value):
    return html_lib.escape(str(value if value is not None else ""), quote=True)


def _hex6(color, fallback="#194335"):
    """Normalise a possibly-8-digit (#RRGGBBAA) ColorField value down to a
    plain 6-digit CSS hex colour."""
    if not color:
        return fallback
    c = str(color)
    if not c.startswith("#"):
        c = f"#{c}"
    return c[:7] if len(c) >= 7 else fallback


def _thumbnail_url(url, size=240):
    """Ask Cloudinary for a small version of the image. Full-size phone
    photos are several MB — slow to download and slow for WeasyPrint to
    decode, which pushed the report past the request timeout."""
    if "res.cloudinary.com" in url and "/upload/" in url:
        return url.replace("/upload/", f"/upload/c_limit,w_{size},h_{size},f_png/", 1)
    return url


def _data_uri(url, timeout=5):
    """Download a remote (Cloudinary) image and inline it as a base64 data
    URI, so the PDF never depends on WeasyPrint being able to reach an
    external host at render time. Returns None on any failure so callers
    can fall back to a placeholder instead of breaking PDF generation."""
    if not url:
        return None
    url = _thumbnail_url(url)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = resp.read()
            content_type = resp.headers.get_content_type() or "image/png"
        return f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"
    except Exception:
        logger.warning("Could not fetch report image from %s", url, exc_info=True)
        return None


# ── Colour palette — banking-grade restraint ───────────────────────────────────
C_DARK   = "#1a1a2e"
C_BODY   = "#2d2d2d"
C_SUBTLE = "#555555"
C_MUTED  = "#888888"
C_BORDER = "#d8d8d8"
C_LIGHT  = "#f5f6f5"

# Score colours — fixed "traffic light" semantics, independent of tenant
# branding (red always means risk, green always means healthy).
C_POOR   = "#c0392b"
C_FAIR   = "#e67e22"
C_GOOD   = "#f0b429"
C_VGOOD  = "#27ae60"
C_EXCEL  = "#1a7a3c"


# ══════════════════════════════════════════════════════════════════════════════
# Credit-score gauge — inline SVG half-circle speedometer
# ══════════════════════════════════════════════════════════════════════════════

def _gauge_svg(score):
    """
    Matches the react-d3-speedometer gauge used in the app (see
    MemberDetailPage.jsx's ReactSpeedometer): score=0 → needle hard LEFT
    into Poor/red, score=100 → needle hard RIGHT into Excellent/green.
    Same 5 segments/labels/colours as on screen, rendered as true SVG so it
    anti-aliases cleanly instead of the old hand-plotted canvas polygon.
    """
    score = max(0, min(100, int(score)))
    W, H = 240, 176
    cx, cy = W / 2, 118
    R, r = 100, 60
    gap = 2.4

    segs = [
        (180, 144, C_POOR),
        (144, 108, C_FAIR),
        (108,  72, C_GOOD),
        ( 72,  36, C_VGOOD),
        ( 36,   0, C_EXCEL),
    ]
    seg_labels = [
        (162, "Poor"), (126, "Fair"), (90, "Good"),
        (54, "V.Good"), (18, "Excl."),
    ]

    def pt(angle_deg, radius):
        a = math.radians(angle_deg)
        return cx + radius * math.cos(a), cy - radius * math.sin(a)

    n = 40
    polygons = []
    for a1, a2, color in segs:
        a1r, a2r = a1 + gap / 2, a2 - gap / 2
        outer = [pt(a1r + i * (a2r - a1r) / n, R) for i in range(n + 1)]
        inner = [pt(a2r - i * (a2r - a1r) / n, r) for i in range(n + 1)]
        pts_str = " ".join(f"{x:.2f},{y:.2f}" for x, y in outer + inner)
        polygons.append(
            f'<polygon points="{pts_str}" fill="{color}" '
            f'stroke="#ffffff" stroke-width="1.8" stroke-linejoin="round" />'
        )

    mid_r = (R + r) / 2
    labels_svg = []
    for angle, label in seg_labels:
        lx, ly = pt(angle, mid_r)
        labels_svg.append(
            f'<text x="{lx:.2f}" y="{ly + 3:.2f}" text-anchor="middle" '
            f'font-size="8.5" font-weight="700" fill="#ffffff" '
            f'font-family="Arial, Liberation Sans, Helvetica, sans-serif">{label}</text>'
        )

    # ── Needle ──────────────────────────────────────────────────────────────
    angle_deg = 180.0 - (score / 100.0) * 180.0
    tip_x, tip_y = pt(angle_deg, R - 8)
    perp = math.radians(angle_deg + 90)
    bh = 4.5
    b1x, b1y = cx + bh * math.cos(perp), cy - bh * math.sin(perp)
    b2x, b2y = cx - bh * math.cos(perp), cy + bh * math.sin(perp)

    return f'''<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <radialGradient id="hubGrad" cx="35%" cy="30%" r="75%">
      <stop offset="0%" stop-color="#43435c" />
      <stop offset="100%" stop-color="{C_DARK}" />
    </radialGradient>
    <filter id="needleShadow" x="-50%" y="-50%" width="200%" height="200%">
      <feDropShadow dx="0.6" dy="0.8" stdDeviation="0.5" flood-color="#000000" flood-opacity="0.28" />
    </filter>
  </defs>
  {''.join(polygons)}
  {''.join(labels_svg)}
  <g filter="url(#needleShadow)">
    <polygon points="{b1x:.2f},{b1y:.2f} {b2x:.2f},{b2y:.2f} {tip_x:.2f},{tip_y:.2f}"
             fill="{C_DARK}" stroke="#ffffff" stroke-width="0.6" />
    <circle cx="{cx:.2f}" cy="{cy:.2f}" r="8.5" fill="url(#hubGrad)" stroke="#ffffff" stroke-width="1.6" />
  </g>
  <text x="{cx:.2f}" y="{cy + 38:.2f}" text-anchor="middle" font-size="30" font-weight="700"
        fill="{C_DARK}" font-family="Arial, Liberation Sans, Helvetica, sans-serif">{score}</text>
  <text x="{cx:.2f}" y="{cy + 52:.2f}" text-anchor="middle" font-size="8.5"
        fill="{C_SUBTLE}" font-family="Arial, Liberation Sans, Helvetica, sans-serif">/ 100</text>
</svg>'''


def _avatar_html(photo_data_uri, accent_hex, size=64):
    """Circular member avatar — real photo if one exists, otherwise a
    generic user-silhouette glyph (never raw "??" text)."""
    if photo_data_uri:
        inner = f'<img src="{_esc(photo_data_uri)}" style="width:100%;height:100%;object-fit:cover;" />'
    else:
        inner = f'''<svg viewBox="0 0 100 100" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
          <rect width="100" height="100" fill="{accent_hex}" />
          <circle cx="50" cy="38" r="16" fill="#ffffff" />
          <circle cx="50" cy="96" r="34" fill="#ffffff" />
        </svg>'''
    return (
        f'<div style="width:{size}px;height:{size}px;border-radius:50%;overflow:hidden;'
        f'border:1px solid {C_BORDER};flex-shrink:0;background:{C_LIGHT};">{inner}</div>'
    )


def _kpi_strip(items):
    cells = "".join(
        f'''<div class="kpi-cell">
              <p class="kpi-label">{_esc(it["label"])}</p>
              <p class="kpi-value">{_esc(it["value"])}</p>
              <p class="kpi-note">{_esc(it.get("note", ""))}</p>
            </div>'''
        for it in items
    )
    return f'<div class="kpi-strip">{cells}</div>'


def _report_filename(report_title):
    """"Jamal Savai Credit Report" → "Jamal_Savai_Credit_Report.pdf"."""
    words = re.sub(r'[\\/:"*?<>|,.;]+', " ", report_title).split()
    return ("_".join(w.capitalize() if w.isupper() else w for w in words) or "Credit_Report") + ".pdf"


def _signature_block(title):
    return f'<div class="sig-block"><div class="sig-line"></div><p class="sig-title">{_esc(title)}</p></div>'


# ══════════════════════════════════════════════════════════════════════════════
# Core report builder
# ══════════════════════════════════════════════════════════════════════════════

def build_pdf(analysis_obj, org_config=None):
    """
    Build the full report and return (pdf_bytes, report_title).

    analysis_obj  — FinancialAnalysis Django model instance
    org_config    — optional dict overriding org name / contact / branding
    """
    org = dict(org_config or {
        "name":    "Credit Sacco",
        "tagline": "Microfinance Intelligence Platform",
        "contact": "",
        "website": "",
        "logo_url": None,
        "brand_color": "#194335",
    })
    brand    = _hex6(org.get("brand_color"), "#194335")

    # ── Unpack model data ──────────────────────────────────────────────────────
    ai      = analysis_obj.ai_result or {}
    score   = int(ai.get("creditScore") or ai.get("credit_score") or 0)
    totals  = ai.get("totals") or {}
    turnover = ai.get("turnover") or {}   # older analyses: none — falls back to totals
    risks   = ai.get("riskFactors") or ai.get("risk_factors") or []
    summary = ai.get("summary") or ""
    period  = ai.get("period") or ""
    bank    = ai.get("bank_name") or ai.get("provider") or ""

    # Older analyses may lack a currency: fall back to the workspace's own.
    from settings.models.localization_settings import LocalizationSettings
    home_ccy = LocalizationSettings.objects.values_list("currency_code", flat=True).first() or "KES"
    currency = ai.get("currency") or home_ccy
    kenyan   = currency == "KES"

    loan_amount   = ai.get("loan_amount") or f"{currency} 0"
    limit_basis   = ai.get("limit_basis") or ""
    limit_note    = f'<p class="kpi-note">Based on {_esc(limit_basis)}</p>' if limit_basis else ""
    loan_decision = ai.get("decision") or ai.get("loan_decision") or "Pending"
    is_rejected   = str(loan_decision).lower() in ("rejected", "declined")

    # Member info — FinancialAnalysis only stores member_id (plain int, no FK),
    # so the actual Member must be looked up explicitly once assigned.
    member = None
    if getattr(analysis_obj, "member_id", None):
        from members.models import Member
        member = Member.objects.select_related("tenant_user").filter(
            pk=analysis_obj.member_id
        ).first()

    # Not assigned yet → use the account holder details printed on the statement.
    holder = ai.get("statement_holder") or {}

    # First and last name only — middle names push it onto two lines.
    tu = member.tenant_user if member else None
    member_name  = (" ".join(p for p in (tu.first_name, tu.last_name) if p).strip() if tu else "") or \
        (member.full_name if member else None) or holder.get("name") or "—"
    member_no    = (member.membership_number if member else None) or ("—" if member else "Not assigned")
    member_phone = (member.phone_number if member else None) or holder.get("phone") or \
        getattr(analysis_obj, "mobile_number", None) or "—"
    member_email = (member.email if member else None) or holder.get("email") or "—"

    photo_url = None
    if member and member.tenant_user and member.tenant_user.profile_picture:
        photo_url = member.tenant_user.profile_picture.url

    # Fetch both images in parallel — each is a network round trip to Cloudinary.
    with ThreadPoolExecutor(max_workers=2) as pool:
        logo_future  = pool.submit(_data_uri, org.get("logo_url"))
        photo_future = pool.submit(_data_uri, photo_url)
        logo_uri, photo_uri = logo_future.result(), photo_future.result()

    date_str    = datetime.date.today().strftime("%-d %B %Y")
    analysis_id = str(analysis_obj.id)

    def fmt(v):
        try:
            return f"{currency} {float(v):,.0f}"
        except (TypeError, ValueError):
            return str(v) if v is not None else "—"

    is_review    = any(w in str(loan_decision).lower() for w in ("review", "cautious", "starter"))
    dec_color    = C_POOR if is_rejected else C_FAIR if is_review else C_EXCEL
    report_title = f"{member_name} Credit Report" if member_name != "—" else f"Credit Report {analysis_id}"

    # ── Letterhead logo box ────────────────────────────────────────────────────
    if logo_uri:
        logo_box = f'<img src="{_esc(logo_uri)}" style="width:100%;height:100%;object-fit:contain;" />'
    else:
        initials = "".join(w[0] for w in org.get("name", "Your Lender").split()[:2]).upper() or "YL"
        logo_box = f'<span class="logo-initials">{_esc(initials)}</span>'

    # ── Member info grid ───────────────────────────────────────────────────────
    def _info(label, value, strong=False):
        cls = "info-value info-value-strong" if strong else "info-value"
        return f'<p class="info-label">{_esc(label)}</p><p class="{cls}">{_esc(value)}</p>'

    member_info_html = f'''
      <div class="member-row">
        {_avatar_html(photo_uri, brand)}
        <div class="member-grid">
          <div>{_info("Full Name", member_name, strong=True)}</div>
          <div>{_info("Membership No.", member_no)}</div>
          <div>{_info("Phone", member_phone)}</div>
          <div>{_info("Email", member_email)}</div>
          <div>{_info("Statement Provider", bank or "—")}</div>
          <div>{_info("Period", period or "—")}</div>
        </div>
      </div>'''

    # ── Risk factors ────────────────────────────────────────────────────────────
    risk_color_map = {"positive": C_EXCEL, "warning": C_FAIR, "negative": C_POOR}

    def _risk_cells(rf):
        if not rf:
            return '<td class="risk-dot-cell"></td><td class="risk-text"></td>'
        color = risk_color_map.get(rf.get("type"), C_SUBTLE)
        return (f'<td class="risk-dot-cell"><span class="risk-dot" style="background:{color}"></span></td>'
                f'<td class="risk-text">{_esc(rf.get("text", ""))}</td>')

    # Two columns, so a detailed assessment still leaves the report on one page.
    risk_rows = "".join(
        f"<tr>{_risk_cells(risks[i])}{_risk_cells(risks[i + 1] if i + 1 < len(risks) else None)}</tr>"
        for i in range(0, len(risks), 2)
    )
    risk_section = f'''
      <div class="section">
        <p class="section-title" style="border-color:{brand}">RISK FACTORS</p>
        <table class="risk-table">{risk_rows}</table>
      </div>''' if risks else ""

    signers  = getattr(analysis_obj, "_signers", {})
    director = signers.get("director",       {"title": "Director"})
    branch_s = signers.get("branch_manager", {"title": "Branch Manager"})
    officer  = signers.get("assessed_by",    {"title": "Credit Officer"})

    body_html = f'''
      <div class="section">
        <p class="section-title-plain">MEMBER INFORMATION</p>
        {member_info_html}
      </div>

      <div class="section">
        <p class="section-title" style="border-color:{brand}">CREDIT SCORE</p>
        <div class="score-row">
          <div class="gauge-col">{_gauge_svg(score)}</div>
          <div class="assess-col">
            <p class="assessment">{_esc(summary)}</p>
            <div class="loan-tbl">
              <div class="loan-cell">
                <p class="kpi-label">LOAN DECISION</p>
                <p class="loan-decision" style="color:{dec_color}">{_esc(loan_decision)}</p>
              </div>
              <div class="loan-cell">
                <p class="kpi-label">RECOMMENDED LIMIT</p>
                <p class="loan-decision" style="color:{C_DARK}">{_esc(loan_amount)}</p>
                {limit_note}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="section">
        <p class="section-title-plain">FINANCIAL SUMMARY</p>
        {_kpi_strip([
            {"label": "Turnover",           "value": fmt(turnover.get("total", totals.get("totalIncome"))),
             "note": (f"≈ {fmt(turnover['monthly'])} a month" if turnover.get("monthly")
                      else f"All money in · {turnover['days']} days" if turnover.get("days") else "All money in")},
            {"label": "Real Income",        "value": fmt(turnover["real_income"]) if "real_income" in turnover else "—",
             "note": (f"Excl. loans & {'M-Pesa' if kenyan else 'mobile money'} top-ups" if turnover.get("source") == "bank"
                      else f"Excl. loans, {'Fuliza' if kenyan else 'overdrafts'}, own transfers")},
            {"label": "Money Out",          "value": fmt(totals.get("totalExpenses")), "note": "Total debits"},
            {"label": "Net Cash Flow",      "value": fmt(totals.get("netFlow")),
             "note": f"{totals.get('transactionCount') or '—'} transactions"},
        ])}
      </div>

      {risk_section}

      <div class="section">
        <p class="section-title" style="border-color:{brand}">DISCLAIMER</p>
        <p class="disclaimer">
          This credit assessment report has been generated using AI-assisted analysis of the
          member's bank statement data. It is intended solely for internal use by authorised
          {_esc(org.get("name", "Credit Sacco"))} personnel and should be considered as one input
          among several when making lending decisions. The score and recommendation herein do
          not constitute a binding credit decision and must be reviewed alongside the
          institution's credit policy, member history, and any additional verification requirements.
        </p>
      </div>

      <div class="section">
        <p class="section-title-plain">AUTHORISATION</p>
        <div class="sig-row">
          {_signature_block(director.get("title", "Director"))}
          {_signature_block(branch_s.get("title", "Branch Manager"))}
          {_signature_block(officer.get("title", "Credit Officer"))}
        </div>
        <p class="report-caption">Report generated on {_esc(date_str)}  ·  Powered by Financial Insight AI</p>
      </div>
    '''

    html = f'''<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>{_esc(report_title)}</title>
<style>
  @page {{
    size: A4;
    margin: 30pt 40pt 40pt 40pt;
    @bottom-left {{ content: element(pageFooterLeft); }}
    @bottom-center {{ content: counter(page) " / " counter(pages); font-size: 6.5pt; color: {C_MUTED}; font-family: Arial, 'Liberation Sans', Helvetica, sans-serif; }}
    @bottom-right {{ content: element(pageFooterRight); }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: Arial, 'Liberation Sans', Helvetica, sans-serif;
    color: {C_BODY};
    font-size: 8.5pt;
    line-height: 1.5;
    margin: 0;
  }}

  #page-footer-left {{
    position: running(pageFooterLeft);
    font-size: 6.5pt; color: {C_MUTED}; font-family: Arial, 'Liberation Sans', Helvetica, sans-serif;
  }}
  #page-footer-right {{
    position: running(pageFooterRight);
    font-size: 6.5pt; color: {C_MUTED}; font-family: Arial, 'Liberation Sans', Helvetica, sans-serif;
  }}

  .letterhead {{
    display: flex; justify-content: space-between; align-items: center; gap: 16px;
    padding-bottom: 10px; border-bottom: 2pt solid {brand};
  }}
  .lh-left {{ display: flex; gap: 12px; align-items: center; min-width: 0; }}
  .logo-box {{
    width: 46px; height: 46px; border-radius: 8px; overflow: hidden; flex-shrink: 0;
    background: {brand}; display: flex; align-items: center; justify-content: center;
  }}
  .logo-initials {{ color: #ffffff; font-weight: 700; font-size: 13pt; }}
  .org-name {{ font-size: 14pt; font-weight: 700; color: {C_DARK}; margin: 0; white-space: nowrap; line-height: 1.2; }}
  .org-tagline, .org-contact {{ font-size: 7.5pt; color: {C_SUBTLE}; margin: 2px 0 0 0; white-space: nowrap; }}
  .lh-right {{ text-align: right; flex-shrink: 0; }}
  .report-title {{ font-size: 13pt; font-weight: 700; color: {brand}; letter-spacing: 0.04em; margin: 0; white-space: nowrap; line-height: 1.2; }}
  .report-meta {{ font-size: 7.5pt; color: {C_SUBTLE}; margin: 3px 0 0 0; }}

  .section {{ margin-top: 13px; }}
  .section-title {{
    font-size: 8.5pt; font-weight: 700; color: {brand}; letter-spacing: 0.04em;
    border-bottom: 0.75pt solid {C_BORDER}; padding-bottom: 5px; margin: 0 0 8px 0;
  }}
  .section-title-plain {{
    font-size: 8.5pt; font-weight: 700; color: {brand}; letter-spacing: 0.04em; margin: 0 0 8px 0;
  }}

  .member-row {{ display: flex; align-items: center; gap: 16px; }}
  .member-grid {{ display: grid; grid-template-columns: 1.15fr 0.95fr 1.25fr; gap: 10px 20px; flex: 1; }}
  .info-label {{ font-size: 6.5pt; font-weight: 700; color: {C_SUBTLE}; text-transform: uppercase; letter-spacing: 0.03em; margin: 0; white-space: nowrap; }}
  .info-value {{ font-size: 8.5pt; color: {C_DARK}; margin: 1px 0 0 0; white-space: nowrap; }}
  .info-value-strong {{ font-weight: 700; font-size: 9.5pt; }}

  .score-row {{ display: flex; align-items: flex-start; gap: 18px; }}
  .gauge-col {{ flex-shrink: 0; border-right: 0.75pt solid {C_BORDER}; padding-right: 18px; }}
  .assess-col {{ flex: 1; padding-left: 2px; }}
  .assessment {{ text-align: justify; font-size: 8pt; line-height: 1.45; color: {C_BODY}; margin: 0 0 10px 0; padding-left: 4px; }}
  /* A table, not flex: WeasyPrint mis-sizes flex boxes whose text wraps,
     which clipped the decision and the limit note. */
  .loan-tbl {{ display: table; width: 100%; table-layout: fixed; border-collapse: separate;
               border: 0.75pt solid {C_BORDER}; border-radius: 4px; }}
  .loan-cell {{ display: table-cell; width: 50%; vertical-align: top; padding: 7px 12px; }}
  .loan-cell:first-child {{ border-right: 0.75pt solid {C_BORDER}; background: {C_LIGHT}; }}
  .loan-decision {{ font-size: 10pt; font-weight: 700; line-height: 1.25; margin: 2px 0 0 0; }}
  .loan-cell .kpi-note {{ margin-top: 3px; line-height: 1.35; }}

  .kpi-strip {{ display: flex; border: 0.75pt solid {C_BORDER}; border-radius: 4px; overflow: hidden; }}
  .kpi-cell {{ flex: 1; padding: 8px 10px; border-right: 0.75pt solid {C_BORDER}; }}
  .kpi-cell:last-child {{ border-right: none; }}
  .kpi-label {{ font-size: 6.5pt; font-weight: 700; color: {C_SUBTLE}; text-transform: uppercase; letter-spacing: 0.03em; margin: 0; }}
  .kpi-value {{ font-size: 9.5pt; font-weight: 700; color: {C_DARK}; margin: 3px 0 2px 0; }}
  .kpi-note {{ font-size: 7pt; color: {C_MUTED}; margin: 0; }}

  .risk-table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
  .risk-table td {{ vertical-align: top; padding: 2.5px 0; }}
  .risk-dot-cell {{ width: 12px; }}
  .risk-dot {{ display: block; width: 5px; height: 5px; border-radius: 50%; margin-top: 4px; }}
  .risk-text {{ width: 50%; font-size: 7.5pt; color: {C_BODY}; line-height: 1.4; padding-right: 14px !important; }}

  .disclaimer {{ font-size: 7pt; color: {C_SUBTLE}; text-align: justify; font-style: italic; line-height: 1.5; margin: 0; }}

  .sig-row {{ display: flex; gap: 24px; margin-top: 18px; page-break-inside: avoid; }}
  .sig-block {{ flex: 1; text-align: center; }}
  .sig-line {{ border-bottom: 0.75pt solid {C_BORDER}; height: 22px; }}
  .sig-title {{ font-size: 6.5pt; color: {C_SUBTLE}; margin: 4px 0 0 0; }}
  .report-caption {{ font-size: 6.5pt; color: {C_MUTED}; font-style: italic; margin-top: 10px; }}
</style>
</head>
<body>

  <div class="letterhead">
      <div class="lh-left">
        <div class="logo-box">{logo_box}</div>
        <div>
          <p class="org-name">{_esc(org.get("name", "Your Lender"))}</p>
          <p class="org-tagline">{_esc(org.get("tagline", "Microfinance Intelligence Platform"))}</p>
          <p class="org-contact">{_esc(org.get("contact", ""))}</p>
        </div>
      </div>
      <div class="lh-right">
        <p class="report-title">CREDIT REPORT</p>
        <p class="report-meta">Date Generated: {_esc(date_str)}</p>
        <p class="report-meta">Analysis ID: #{_esc(analysis_id)}</p>
      </div>
  </div>

  <div id="page-footer-left">{_esc(org.get("name", "Credit Sacco"))}  ·  CONFIDENTIAL</div>
  <div id="page-footer-right">Ref: #{_esc(analysis_id)}  ·  {_esc(org.get("website", ""))}</div>

  {body_html}

</body>
</html>'''

    pdf_bytes = HTML(string=html).write_pdf()
    return pdf_bytes, report_title


# ══════════════════════════════════════════════════════════════════════════════
# DRF View
# ══════════════════════════════════════════════════════════════════════════════

class FinancialReportView(APIView):
    """
    GET /api/v1/insights/financial/<pk>/report/

    Returns a PDF file download.
    """
    permission_classes = [IsAuthenticated, can("insights", "view")]

    def get(self, request, analysis_id):
        try:
            analysis = FinancialAnalysis.objects.get(pk=analysis_id)
        except FinancialAnalysis.DoesNotExist:
            raise NotFound("Analysis not found.")

        # Org config comes from the tenant's own OrganizationProfile (Settings →
        # Organization) — NOT clients.ClientProfile, which is a separate public-
        # schema onboarding/billing record with its own unrelated logo field.
        from settings.models.organization_profile import OrganizationProfile
        org_profile = OrganizationProfile.objects.filter(id=1).first()

        contact_bits = [
            b for b in [
                getattr(org_profile, "primary_email", None),
                getattr(org_profile, "primary_phone", None),
                getattr(org_profile, "city", None),
            ] if b
        ]

        org_config = {
            "name":    (org_profile.organization_name if org_profile else None)
                       or getattr(request.tenant, "organization_name", None)
                       or "Credit Sacco",
            "tagline": "Microfinance Intelligence Platform",
            "contact": "  ·  ".join(contact_bits),
            "website": getattr(org_profile, "website", None) or "",
            "logo_url": org_profile.logo.url if org_profile and org_profile.logo else None,
            "brand_color": getattr(org_profile, "brand_primary_color", None) or "#194335",
        }

        try:
            pdf_bytes, report_title = build_pdf(analysis, org_config=org_config)
        except Exception:
            logger.exception("Credit report PDF failed for analysis #%s", analysis.pk)
            raise

        filename = _report_filename(report_title)

        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        # ASCII filename for old browsers, RFC 5987 filename* for names with
        # accents — a non-latin-1 name in a plain header raises in Django.
        ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode() or "Credit_Report.pdf"
        response["Content-Disposition"] = (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{urllib.parse.quote(filename)}"
        )
        response["Content-Length"]      = len(pdf_bytes)
        return response
