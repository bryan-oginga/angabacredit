# loans/api/views/loan_reports.py
from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape
from datetime import date, timedelta, datetime
from decimal import Decimal, ROUND_HALF_UP

from django.db import connection
from django.db.models import (
    Count, F, OuterRef, Q, Subquery, Sum, ExpressionWrapper,
    DecimalField as DjDecimalField,
)
from django.http import FileResponse
from django.utils import timezone

from settings.utils import tenant_localdate

from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView


# ── Stub renderers ─────────────────────────────────────────────────────────────
# DRF intercepts ?format=<x> for content negotiation before the view runs.
# Registering these stubs tells DRF that "excel" and "pdf" are valid formats,
# so the request reaches get(). The actual bytes are returned via FileResponse,
# which bypasses DRF's render pipeline entirely — render() is never called.

class _ExcelRenderer(BaseRenderer):
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    format = "excel"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class _PDFRenderer(BaseRenderer):
    media_type = "application/pdf"
    format = "pdf"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data

from loans.models import LoanApplication, LoanRepayment, LoanRepaymentSchedule
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.scoping import scope_request, GL_LOOKUPS, SCHEDULE_LOOKUPS
from lendpoint.pdf.reportlab_kit import title_case

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from reportlab.lib.pagesizes import A3, A4, landscape as rl_landscape
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Table, Paragraph
from tenant_accounts.permissions.base import CanExportReport, can


# ── Constants ─────────────────────────────────────────────────────────────────

_ZERO = Decimal("0.00")


# ── Shared ORM subqueries ──────────────────────────────────────────────────────

def _repayment_sum_subq():
    """Sum of all repayment ledger entries (mpesa + manual) for a given loan."""
    return Subquery(
        GeneralLedger.objects
        .filter(
            loan_application=OuterRef("pk"),
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            entry_type=GeneralLedger.EntryType.CREDIT,
        )
        .values("loan_application")
        .annotate(s=Sum("amount"))
        .values("s")[:1],
        output_field=DjDecimalField(max_digits=14, decimal_places=2),
    )


def _last_payment_date_subq():
    """Most-recent repayment transaction_date for a given loan (mpesa + manual)."""
    return Subquery(
        GeneralLedger.objects
        .filter(
            loan_application=OuterRef("pk"),
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            entry_type=GeneralLedger.EntryType.CREDIT,
        )
        .order_by("-transaction_date")
        .values("transaction_date")[:1],
    )


def _overdue_amount_subq(cutoff: date):
    """
    Sum of (amount_due + penalty_amount - amount_paid) for unpaid overdue
    schedule rows. Mirrors BALANCE_REMAINING_EXPR but avoids importing it via
    direct field arithmetic so Sum distributes correctly.
    """
    return Subquery(
        LoanRepaymentSchedule.objects
        .filter(loan=OuterRef("pk"), is_paid=False, due_date__lt=cutoff)
        .values("loan")
        .annotate(
            s=Sum("amount_due") + Sum("penalty_amount") - Sum("amount_paid")
        )
        .values("s")[:1],
        output_field=DjDecimalField(max_digits=14, decimal_places=2),
    )


# ── Utility helpers ────────────────────────────────────────────────────────────

def _org_name() -> str:
    tenant = getattr(connection, "tenant", None)
    if tenant:
        return getattr(tenant, "organization_name", "Organization")
    return "Organization"


def _currency() -> str:
    """The organisation's currency (Settings → Localization), e.g. "KSh"."""
    try:
        from settings.models.localization_settings import LocalizationSettings
        loc = LocalizationSettings.objects.first()
        return (loc and loc.currency_symbol) or "KES"
    except Exception:
        return "KES"


def _generated_at() -> str:
    """Now, in the organisation's timezone, for "generated …" lines."""
    return timezone.localtime(timezone.now()).strftime("%d %b %Y, %H:%M")


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _parse_dates(request) -> tuple[date, date]:
    """Parse start_date/end_date query params, falling back to the current month."""
    # tenant_localdate(), not timezone.now().date() — the latter is the UTC
    # calendar day even when the tenant's timezone is "active" on this thread,
    # since .date() on an already-UTC datetime never consults the active tz.
    # That silently shifted the default range (and the "Today" preset when a
    # caller relies on this fallback) by a day for any tenant east of UTC
    # during their early-morning hours.
    today = tenant_localdate()
    start = _parse_date(request.query_params.get("start_date"))
    end   = _parse_date(request.query_params.get("end_date"))
    if start is None:
        start = today.replace(day=1)
    if end is None:
        end = today
    return start, end


def _officer_filter(qs, request, lookup):
    """?officer_id=<id> — the report page's "All officers" picker (scoping already applied)."""
    officer_id = request.query_params.get("officer_id")
    if officer_id and officer_id.isdigit():
        qs = qs.filter(**{lookup: int(officer_id)})
    return qs


def _d(v) -> Decimal:
    if v is None:
        return _ZERO
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _date_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        # The tenant's calendar day, not UTC's (a 00:30 EAT payment is the same day in the journal).
        return tenant_localdate(v).isoformat()
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def _subtitle(start: date | None, end: date | None) -> str:
    fmt = "%d %b %Y"
    parts = []
    if start:
        parts.append(start.strftime(fmt))
    if end:
        parts.append(end.strftime(fmt))
    return " – ".join(parts) if parts else "All Dates"


def _log_export(title, subtitle, kind):
    """Downloads of report data go on the Activity Log."""
    from tenantaudit.activity import log_event
    period = f" — {subtitle}" if subtitle else ""
    log_event("export", "export", f"Exported {title}{period} ({kind})", object_type="report", object_label=title)


# ── Generic Excel builder ─────────────────────────────────────────────────────

def _number_format(cell, c_idx, numeric_cols):
    """Thousands separators on numeric columns — the value stays a number Excel can sum."""
    if numeric_cols and c_idx in numeric_cols and not isinstance(cell.value, bool):
        if isinstance(cell.value, (float, Decimal)):
            cell.number_format = "#,##0.00"
        elif isinstance(cell.value, int):
            cell.number_format = "#,##0"


def _excel_response(
    *,
    title: str,
    subtitle: str,
    headers: list[str],
    rows: list[list],
    filename: str,
    numeric_cols: set[int] | None = None,   # 1-based column indices
    bold_rows: set[int] | None = None,      # 0-based indices into rows: group subtotals
    total_row: bool | None = None,          # rows ends with a totals row (None: if it says TOTAL)
) -> FileResponse:
    """
    One sheet: the organisation's name and its contacts centred on top, the
    report title and period, the table in the brand colours, then a footer —
    and set up to print
    landscape, one page wide, centred, with the header row on every page.
    """
    from openpyxl.styles import Border, Side
    from openpyxl.worksheet.page import PageMargins
    from lendpoint.pdf import brand

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.sheet_view.showGridLines = False
    n_cols = max(len(headers), 1)
    last_col = get_column_letter(n_cols)

    lh = brand.tenant_letterhead(_org_name())
    primary = brand.hex6(lh.get("primary"), brand.GREEN)
    secondary = brand.hex6(lh.get("secondary"), brand.LIME)
    p6, s6 = primary[1:], secondary[1:]
    on_primary = "0F2B22" if brand.is_light(primary) else "FFFFFF"
    muted, ink = "6B8578", "0F2B22"
    fill = lambda hex6: PatternFill(start_color=hex6, end_color=hex6, fill_type="solid")  # noqa: E731

    def line(r, text, font, height=None, indent=0):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n_cols)
        cell = ws.cell(row=r, column=1, value=text)
        cell.font = font
        cell.alignment = Alignment(vertical="center", indent=indent)
        if height:
            ws.row_dimensions[r].height = height

    # ── Column widths: what each column shows — figures as formatted — or
    # the header's longest word.
    def shown(val):
        if isinstance(val, (float, Decimal)):
            return f"{val:,.2f}"
        if isinstance(val, int) and not isinstance(val, bool):
            return f"{val:,}"
        return "" if val is None else str(val)

    widths = []
    for c_idx in range(n_cols):
        longest = max((len(w) for w in str(headers[c_idx]).split()), default=0) + 2 if c_idx < len(headers) else 0
        for row in rows:
            if c_idx < len(row):
                longest = max(longest, len(shown(row[c_idx])))
        widths.append(min(max(longest + 2, 9), 40))
    for c_idx, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c_idx)].width = w

    # ── Letterhead: the organisation's name, then its contacts on one line —
    # both centred across the table — a spacer, then the report name and its
    # period, left-aligned above the table. No logo (it only crowds a sheet).
    def block(r, text, font, align="left", height=None):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n_cols)
        cell = ws.cell(row=r, column=1, value=text)
        cell.font = font
        cell.alignment = Alignment(horizontal=align, vertical="center", shrink_to_fit=True)
        if height:
            ws.row_dimensions[r].height = height

    order = {"address": 0, "phone": 1, "website": 2, "email": 3}
    contacts = [v for _, v in sorted(lh.get("contacts") or [], key=lambda kv: order.get(kv[0], 9))] or list(
        lh.get("lines") or [])
    block(1, lh["name"], Font(bold=True, size=16, color=p6), align="center", height=28)
    block(2, "     |     ".join(contacts), Font(size=9.5, color=muted), align="center", height=18)
    for c in range(1, n_cols + 1):  # a thin brand rule under the contacts
        ws.cell(row=2, column=c).border = Border(bottom=Side(style="thin", color=p6))
    ws.row_dimensions[3].height = 10
    block(4, title_case(title), Font(bold=True, size=13, color=p6), height=22)
    block(5, subtitle, Font(size=9.5, color=muted), height=16)
    header_row = 7

    # ── Table ────────────────────────────────────────────────────────────────
    hair = Side(style="thin", color="DDE6E0")
    for c, hdr in enumerate(headers, 1):
        cell = ws.cell(row=header_row, column=c, value=hdr)
        cell.font = Font(bold=True, color=on_primary, size=9)
        cell.fill = fill(p6)
        cell.alignment = Alignment(horizontal="right" if numeric_cols and c in numeric_cols else "left",
                                   vertical="center", wrap_text=True)
    ws.row_dimensions[header_row].height = 30
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    # Callers that already end `rows` with their own TOTAL row (the report
    # pack) get it styled as totals rather than a second, summed one.
    has_total = bool(rows) and (str(rows[-1][0]).strip().upper() == "TOTAL" if total_row is None else total_row)
    body = rows[:-1] if has_total else rows
    zebra, sub_fill = fill(brand.tint(primary, 0.04)[1:]), fill(brand.tint(primary, 0.08)[1:])
    data_font, sub_font = Font(size=9, color=ink), Font(size=9, bold=True, color=p6)
    bold_rows = bold_rows or set()
    last_data_row = header_row
    for i, row_data in enumerate(body):
        r_idx = header_row + 1 + i
        sub = i in bold_rows
        row_fill = sub_fill if sub else zebra if i % 2 else None
        for c_idx in range(1, n_cols + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.value = row_data[c_idx - 1] if c_idx - 1 < len(row_data) else None
            cell.font = sub_font if sub else data_font
            _number_format(cell, c_idx, numeric_cols)
            if row_fill:
                cell.fill = row_fill
            cell.border = Border(bottom=Side(style="thin", color=p6) if sub else hair)
            cell.alignment = Alignment(vertical="center")
        ws.row_dimensions[r_idx].height = 16
        last_data_row = r_idx

    totals = None
    if has_total:
        totals = rows[-1]
    elif numeric_cols and rows and total_row is None:
        totals = ["TOTAL"] + [
            float(sum(r[c - 1] for r in rows if isinstance(r[c - 1], (int, float, Decimal))))
            if c in numeric_cols else None
            for c in range(2, n_cols + 1)
        ]
    if totals:
        last_data_row += 1
        for c_idx in range(1, n_cols + 1):
            cell = ws.cell(row=last_data_row, column=c_idx)
            cell.value = totals[c_idx - 1] if c_idx - 1 < len(totals) else None
            _number_format(cell, c_idx, numeric_cols)
            cell.fill = fill(brand.tint(primary, 0.14)[1:])
            cell.font = Font(bold=True, size=9, color=p6)
            cell.border = Border(top=Side(style="medium", color=s6), bottom=Side(style="thin", color=p6))
            cell.alignment = Alignment(vertical="center")
        ws.row_dimensions[last_data_row].height = 18

    # ── Footer (on the sheet, and on every printed page) ─────────────────────
    foot = last_data_row + 2
    for c in range(1, n_cols + 1):
        ws.cell(row=foot, column=c).border = Border(top=Side(style="thin", color=s6 if c == 1 else p6))
    line(foot, f"{lh['name']}  ·  Confidential  ·  Amounts in {_currency()}  ·  Generated {_generated_at()}",
         Font(size=8, bold=True, color=p6))
    line(foot + 1, lh["footer_contact"], Font(size=8, color=muted))

    ws.oddFooter.left.text = lh["name"]
    ws.oddFooter.center.text = title
    ws.oddFooter.right.text = "Page &P of &N"
    for part in (ws.oddFooter.left, ws.oddFooter.center, ws.oddFooter.right):
        part.size, part.color = 8, p6

    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3 if n_cols > 16 else ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.6, header=0.25, footer=0.3)
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.print_area = f"A1:{last_col}{foot + 1}"

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    _log_export(title, subtitle, "Excel")
    today_tag = date.today().strftime("%Y_%m_%d")
    return FileResponse(
        buffer,
        as_attachment=True,
        filename=f"{filename}_{today_tag}.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ── Generic PDF builder ────────────────────────────────────────────────────────

def _pdf_response(
    *,
    title: str,
    subtitle: str,
    headers: list[str],
    rows: list[list],
    filename: str,
    col_widths_cm: list[float] | None = None,
    bold_rows: set[int] | None = None,      # 0-based indices into rows: group subtotals
    total_row: bool | None = None,          # rows ends with a totals row (None: if it says Total…)
) -> FileResponse:
    from lendpoint.pdf import brand
    from lendpoint.pdf.reportlab_kit import (
        FRAME_PAD, _colors, data_table_style, footer_canvas, letterhead, styles as pdf_styles,
    )

    buffer = io.BytesIO()
    lh = brand.tenant_letterhead(_org_name())
    primary, _, on_primary = _colors(lh)
    generated_at = _generated_at()
    # Very wide tables (a full arrears or loan-balance listing) go on A3, which
    # still prints scaled to A4, rather than squeezing amounts until they wrap.
    wide = len(headers) > 16
    page_size = rl_landscape(A3 if wide else A4)
    # Same margin left, right and top; the bottom one leaves room for the footer.
    side = 1.2 * cm
    usable_w = page_size[0] - 2 * side
    table_w = usable_w - 2 * FRAME_PAD

    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        rightMargin=side,
        leftMargin=side,
        topMargin=side,
        bottomMargin=2.2 * cm,
        title=f"{lh['name']} {title}",
        author=brand.PLATFORM_NAME,
    )
    st = pdf_styles()

    elements = letterhead(lh, title, [escape(subtitle), f"Amounts in {escape(_currency())}"], usable_w)

    if not rows:
        elements.append(Paragraph("No data for the selected filters.", st["body"]))
    else:
        n_cols = len(headers)
        body = [[str(v) if v is not None else "" for v in row] for row in rows]
        numeric = re.compile(r"^-?(KES\s*)?[\d,]+(\.\d+)?\s?%?$")
        numeric_cols = [
            c for c in range(n_cols)
            if any(len(r) > c and r[c] for r in body)
            and all(len(r) <= c or not r[c] or numeric.match(r[c].strip()) for r in body)
        ]
        if col_widths_cm:
            t_widths = [w * cm for w in col_widths_cm]
            if sum(t_widths) > table_w:  # scale down to the page rather than run off its edge
                t_widths = [w * table_w / sum(t_widths) for w in t_widths]
        else:
            # Share the width by what each column holds rather than equally:
            # figures get room to stay on one line (bold totals included), text
            # (names, products) is capped and wraps, and a header needs its
            # longest word.
            text_cap = 16 if n_cols > 20 else 26

            def need(c):
                vals = [r[c] for r in body if len(r) > c and r[c]]
                longest = max((len(v) for v in vals), default=0)
                word = max((len(w) for w in str(headers[c]).split()), default=0) + 1  # bold head
                # Figures and short single tokens (dates, phones, refs) stay on one line.
                whole = c in numeric_cols or (longest <= 14 and all(" " not in v for v in vals))
                fit = longest * 1.25 + 1 if whole else min(longest, text_cap)
                return max(fit, word, 4)
            weights = [need(c) for c in range(n_cols)]
            t_widths = [table_w * w / sum(weights) for w in weights]

        # Smaller type as the table widens; cells wrap instead of overflowing.
        font = (6.8 if n_cols <= 10 else 6.2 if n_cols <= 15 else 5.6 if not wide
                else 6.6 if n_cols <= 20 else 6.0)
        head_style = st["head"].clone("lp_head_small", fontSize=font + 0.2, leading=font + 1.8, textColor=on_primary)
        head_right = head_style.clone("lp_head_small_r", alignment=2)
        cell_style = st["cell"].clone("lp_cell_small", fontSize=font, leading=font + 1.6)
        cell_right = cell_style.clone("lp_cell_small_r", alignment=2)
        bold_style = cell_style.clone("lp_cell_bold", fontName="Helvetica-Bold", textColor=primary)
        bold_right = bold_style.clone("lp_cell_bold_r", alignment=2)

        has_total = bool(body) and (str(body[-1][0]).strip().lower().startswith("total")
                                    if total_row is None else total_row)
        cells = []
        bold_rows = bold_rows or set()
        for i, row in enumerate(body):
            bold = (has_total and i == len(body) - 1) or i in bold_rows
            cells.append([
                Paragraph(escape(v), (bold_right if bold else cell_right) if c in numeric_cols
                          else (bold_style if bold else cell_style))
                for c, v in enumerate(row)
            ])
        table_data = [[Paragraph(escape(str(h)), head_right if c in numeric_cols else head_style)
                       for c, h in enumerate(headers)]] + cells

        tbl = Table(table_data, colWidths=t_widths, repeatRows=1, hAlign="CENTER")
        tbl.setStyle(data_table_style(
            len(table_data), font_size=font, numeric_cols=numeric_cols, total_row=has_total, padding=3.2, lh=lh,
        ))
        sub_bg = colors.HexColor(brand.tint(brand.hex6(lh.get("primary"), brand.GREEN), 0.07))
        sub_cmds = [cmd for i in bold_rows if i < len(body) - (1 if has_total else 0)
                    for cmd in (("BACKGROUND", (0, i + 1), (-1, i + 1), sub_bg),
                                ("LINEABOVE", (0, i + 1), (-1, i + 1), 0.6, primary))]
        if sub_cmds:
            tbl.setStyle(sub_cmds)
        if n_cols > 15:  # narrower side padding so the space goes to the figures
            tbl.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)])
        elements.append(tbl)

    centre = f"{title}  ·  {subtitle}"
    if len(centre) > 95:
        centre = centre[:94] + "…"
    doc.build(elements, canvasmaker=footer_canvas(
        lh, f"Confidential  ·  generated {generated_at}", side=side, centre=centre))
    buffer.seek(0)
    today_tag = date.today().strftime("%Y_%m_%d")
    _log_export(title, subtitle, "PDF")
    return FileResponse(
        buffer,
        as_attachment=True,
        filename=f"{filename}_{today_tag}.pdf",
        content_type="application/pdf",
    )


# ── ENDPOINT 1 — Loan Book ─────────────────────────────────────────────────────

_LOAN_BOOK_HEADERS = [
    "Client Name", "Membership #", "Phone", "Application Ref", "Product",
    "Applied", "Approved", "Disbursed", "Due Date",
    "Principal", "Rate %", "Yield", "Legal Fee", "Proc. Fee",
    "Total Repayment", "Amount Paid", "Outstanding",
    "Status", "Days Overdue", "Penalty", "Profit", "Rollover?", "Sub-status",
]

# 1-based indices of numeric columns in the loan book table
_LOAN_BOOK_NUMERIC = {10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21}


def _loan_book_pdf_table(rows_json):
    """
    The PDF shows the loan book as the page does — 13 columns that fit A4
    landscape (Excel keeps all 22). Fees (legal + processing) only when the
    organisation charges any.
    """
    money = lambda v: f"{_d(v):,.2f}"  # noqa: E731
    day = lambda v: datetime.strptime(v[:10], "%Y-%m-%d").strftime("%d/%m/%Y") if v else "—"  # noqa: E731
    with_fees = any(_d(r["legal_fee"]) + _d(r["processing_fee"]) for r in rows_json)
    headers = ["Client", "Loan Ref", "Product", "Applied", "Disbursed", "Principal", "Interest",
               *(["Fees"] if with_fees else []), "Repaid", "Due Date", "Balance", "Status", "Margin"]
    keys = ["principal_amount", "loan_yield", "fees", "amount_paid", "outstanding_balance", "profit"]
    totals = dict.fromkeys(keys, _ZERO)
    table = []
    for r in rows_json:
        fees = _d(r["legal_fee"]) + _d(r["processing_fee"])
        for k in keys:
            totals[k] += fees if k == "fees" else _d(r[k])
        table.append([
            r["member_name"], r["application_ref"] or "", r["loan_product_name"] or "",
            day(r["application_date"]), day(r["disbursement_date"]),
            money(r["principal_amount"]), money(r["loan_yield"]), *([money(fees)] if with_fees else []),
            money(r["amount_paid"]), day(r["due_date"]), money(r["outstanding_balance"]),
            str(r["loan_status"]).replace("_", " ") + (f" · {r['sub_status']}" if r.get("sub_status") else ""),
            money(r["profit"]),
        ])
    if table:
        table.append([
            f"TOTAL · {len(rows_json)} loans", "", "", "", "", money(totals["principal_amount"]),
            money(totals["loan_yield"]), *([money(totals["fees"])] if with_fees else []),
            money(totals["amount_paid"]), "", money(totals["outstanding_balance"]), "", money(totals["profit"]),
        ])
    return headers, table


class LoanBookReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", ("loan_book", "closed_loans", "overview")), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        status_filter = request.query_params.get("status", "All")
        fmt = request.query_params.get("format", "json")
        today = tenant_localdate()
        from settings.utils import counts_due_date, days_past_due
        inclusive = counts_due_date()

        # A loan applied on an earlier day but approved/disbursed within the
        # selected range must still show up — otherwise "Today" (start=end=today)
        # hides every loan that was disbursed today unless it was also *applied*
        # today, which is the common case for approvals/disbursements happening
        # days after the original application.
        in_range = Q(application_date__date__gte=start_date, application_date__date__lte=end_date) | \
            Q(approval_date__date__gte=start_date, approval_date__date__lte=end_date) | \
            Q(disbursement_date__date__gte=start_date, disbursement_date__date__lte=end_date)

        qs = (
            LoanApplication.objects
            .select_related("applicant__tenant_user", "loan_product", "sub_status")
            .annotate(
                amount_paid_agg=_repayment_sum_subq(),
                last_payment_date_agg=_last_payment_date_subq(),
            )
            .order_by("-application_date")
            .filter(in_range)
        )
        qs = _officer_filter(scope_request(qs, request), request, "assigned_officer_id")

        if status_filter and status_filter != "All":
            if status_filter == "Overdue":
                qs = qs.filter(
                    loan_status__in=[
                        LoanApplication.LoanStatus.ACTIVE,
                        LoanApplication.LoanStatus.DISBURSED,
                    ],
                    due_date__lt=today,
                )
            else:
                qs = qs.filter(loan_status=status_filter)
        # ?sub_status=<id> | none — the organisation's own sub-statuses.
        from loans.services.sub_status import filter_loans
        qs = filter_loans(qs, request.query_params.get("sub_status"))

        rows_json = []
        rows_table = []

        for loan in qs:
            member = loan.applicant
            amount_paid = _d(loan.amount_paid_agg)
            is_unpaid_open = loan.loan_status in (
                LoanApplication.LoanStatus.ACTIVE,
                LoanApplication.LoanStatus.DISBURSED,
            )
            if is_unpaid_open:
                # Currently overdue — still outstanding past the due date.
                days_overdue = days_past_due(loan.due_date, today, inclusive)
            elif loan.loan_status == LoanApplication.LoanStatus.CLOSED:
                # Loan is fully repaid — surface how late the final payment
                # was, so staff can weigh a member's repayment history (e.g.
                # for a second-loan decision) even though nothing is due now.
                last_payment_date = loan.last_payment_date_agg
                last_payment_day = (
                    tenant_localdate(last_payment_date) if isinstance(last_payment_date, datetime) else last_payment_date
                )
                days_overdue = (
                    max((last_payment_day - loan.due_date).days, 0)
                    if loan.due_date and last_payment_day
                    else 0
                )
            else:
                days_overdue = 0
            profit = _d(loan.loan_yield) + _d(loan.legal_fee) + _d(loan.processing_fee)

            row_json = {
                "member_name":        member.full_name,
                "membership_number":  member.membership_number,
                "phone":              member.phone_number,
                "application_ref":    loan.application_ref,
                "loan_product_name":  loan.loan_product.name if loan.loan_product else "",
                "application_date":   _date_str(loan.application_date),
                "approval_date":      _date_str(loan.approval_date),
                "disbursement_date":  _date_str(loan.disbursement_date),
                "due_date":           loan.due_date.isoformat() if loan.due_date else "",
                "principal_amount":   _d(loan.principal_amount),
                "interest_rate":      _d(loan.interest_rate),
                "loan_yield":         _d(loan.loan_yield),
                "legal_fee":          _d(loan.legal_fee),
                "processing_fee":     _d(loan.processing_fee),
                "total_repayment":    _d(loan.total_repayment),
                "amount_paid":        amount_paid,
                "outstanding_balance": _d(loan.outstanding_balance),
                "loan_status":        loan.loan_status,
                "days_overdue":       days_overdue,
                "loan_penalty":       _d(loan.loan_penalty),
                "profit":             profit,
                "is_rollover":        loan.rolled_over_from_id is not None,
                "sub_status":         loan.effective_sub_status.name if loan.effective_sub_status else "",
            }
            rows_json.append(row_json)

            rows_table.append([
                member.full_name,
                member.membership_number,
                member.phone_number,
                loan.application_ref,
                loan.loan_product.name if loan.loan_product else "",
                _date_str(loan.application_date),
                _date_str(loan.approval_date),
                _date_str(loan.disbursement_date),
                loan.due_date.isoformat() if loan.due_date else "",
                float(_d(loan.principal_amount)),
                float(_d(loan.interest_rate)),
                float(_d(loan.loan_yield)),
                float(_d(loan.legal_fee)),
                float(_d(loan.processing_fee)),
                float(_d(loan.total_repayment)),
                float(amount_paid),
                float(_d(loan.outstanding_balance)),
                loan.loan_status,
                days_overdue,
                float(_d(loan.loan_penalty)),
                float(profit),
                "Yes" if loan.rolled_over_from_id else "No",
                row_json["sub_status"],
            ])

        sub = _subtitle(start_date, end_date)

        if fmt == "excel":
            return _excel_response(
                title="Loan Book Report",
                subtitle=sub,
                headers=_LOAN_BOOK_HEADERS,
                rows=rows_table,
                filename="loan_book",
                numeric_cols=_LOAN_BOOK_NUMERIC,
            )
        if fmt == "pdf":
            headers, table = _loan_book_pdf_table(rows_json)
            status_note = f" · {status_filter} loans" if status_filter and status_filter != "All" else ""
            return _pdf_response(
                title="Loan Book Report",
                subtitle=f"{sub}{status_note} · {len(rows_json)} loans",
                headers=headers,
                rows=table,
                filename="loan_book",
                total_row=bool(table),
            )
        return Response(rows_json)


# ── ENDPOINT 2 — Collections ───────────────────────────────────────────────────

_COLLECTIONS_HEADERS = [
    "Repayment Date", "Client Name", "Membership #", "Phone",
    "Application Ref", "Amount", "Method", "Reference", "Type",
]

_COLLECTIONS_NUMERIC = {6}


class CollectionsReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", ("collections", "overview")), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        fmt = request.query_params.get("format", "json")
        if request.query_params.get("view") == "expected":
            return _expected_collections_response(request, start_date, end_date, fmt)

        qs = (
            GeneralLedger.objects
            .select_related("member__tenant_user", "loan_application")
            .filter(
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
                transaction_date__date__gte=start_date,
                transaction_date__date__lte=end_date,
            )
            .order_by("-transaction_date")
        )
        qs = _officer_filter(scope_request(qs, request, **GL_LOOKUPS), request,
                             "loan_application__assigned_officer_id")

        rows_json = []
        rows_table = []
        total_amount = _ZERO

        for entry in qs:
            member = entry.member
            loan = entry.loan_application
            amount = _d(entry.amount)
            total_amount += amount

            # Normalise method label: manual_repayment → manual, mpesa_c2b_callback → mpesa
            origin = entry.ledger_origin or ""
            if entry.transaction_type == GeneralLedger.TransactionType.MANUAL_REPAYMENT:
                method = "manual"
            elif "mpesa" in origin:
                method = "mpesa"
            elif origin.startswith("kopokopo"):
                method = "kopokopo"
            elif "ussd" in origin:
                method = "ussd"
            else:
                method = origin or "unknown"

            row_json = {
                "repayment_date":    _date_str(entry.transaction_date),
                "member_name":       member.full_name if member else "",
                "membership_number": member.membership_number if member else "",
                "phone":             member.phone_number if member else "",
                "application_ref":   loan.application_ref if loan else "",
                "amount":            amount,
                "repayment_method":  method,
                "reference":         entry.reference or entry.mpesa_receipt or "",
                "repayment_type":    entry.transaction_type,
            }
            rows_json.append(row_json)

            rows_table.append([
                _date_str(entry.transaction_date),
                member.full_name if member else "",
                member.membership_number if member else "",
                member.phone_number if member else "",
                loan.application_ref if loan else "",
                float(amount),
                method,
                entry.reference or entry.mpesa_receipt or "",
                entry.transaction_type,
            ])

        # Totals row appended to JSON response only
        rows_json.append({"is_totals_row": True, "amount": total_amount})

        sub = _subtitle(start_date, end_date)

        if fmt == "excel":
            return _excel_response(
                title="Collections Report",
                subtitle=sub,
                headers=_COLLECTIONS_HEADERS,
                rows=rows_table,
                filename="collections",
                numeric_cols=_COLLECTIONS_NUMERIC,
            )
        if fmt == "pdf":
            return _pdf_response(
                title="Collections Report",
                subtitle=sub,
                headers=_COLLECTIONS_HEADERS,
                rows=rows_table,
                filename="collections",
            )
        return Response(rows_json)


# ── Expected collections — instalments that fall due in the period ────────────
# "What was supposed to be collected": every scheduled instalment (plus its
# penalty) due in the range on a released loan, and how much of it is paid as
# at today. Same basis as the report pack's Collection Rate, so the two agree.

_EXPECTED_HEADERS = [
    "Due Date", "Client Name", "Membership #", "Phone", "Application Ref",
    "Loan Officer", "Instalment", "Amount Due", "Paid", "Balance", "Status",
]

_EXPECTED_NUMERIC = {8, 9, 10}


def _expected_schedule(request, start: date, end: date):
    S = LoanApplication.LoanStatus
    qs = LoanRepaymentSchedule.objects.filter(
        due_date__gte=start, due_date__lte=end,
        loan__loan_status__in=[S.ACTIVE, S.DISBURSED, S.CLOSED, S.WRITTEN_OFF],
    )
    return _officer_filter(scope_request(qs, request, **SCHEDULE_LOOKUPS), request, "loan__assigned_officer_id")


def _expected_totals(sched_qs) -> dict:
    """{expected, expected_paid, expected_balance, expected_loans, expected_rate} for a schedule queryset."""
    agg = sched_qs.aggregate(
        due=Sum(F("amount_due") + F("penalty_amount")),
        paid=Sum("amount_paid"),
        loans=Count("loan_id", distinct=True),
    )
    due, paid = _d(agg["due"]), _d(agg["paid"])
    paid = min(paid, due) if due > _ZERO else paid  # an overpaid instalment doesn't push the rate past 100%
    return {
        "expected":         due,
        "expected_paid":    paid,
        "expected_balance": max(due - paid, _ZERO),
        "expected_loans":   agg["loans"] or 0,
        "expected_rate":    (paid / due * 100).quantize(Decimal("0.01")) if due > _ZERO else _ZERO,
    }


def _expected_collections_response(request, start: date, end: date, fmt: str):
    today = tenant_localdate()
    qs = (
        _expected_schedule(request, start, end)
        .select_related("loan__applicant__tenant_user", "loan__assigned_officer")
        .order_by("due_date", "loan__application_ref", "installment_number")
    )

    rows_json, rows_table = [], []
    for inst in qs:
        loan = inst.loan
        member = loan.applicant
        officer = loan.assigned_officer if loan.assigned_officer_id else None
        officer_name = f"{officer.first_name} {officer.last_name}".strip() if officer else ""
        due = _d(inst.amount_due) + _d(inst.penalty_amount)
        paid = _d(inst.amount_paid)
        balance = max(due - paid, _ZERO)
        if inst.is_paid or balance == _ZERO:
            status = "Paid"
        elif paid > _ZERO:
            status = "Partly paid"
        elif inst.due_date < today:
            status = "Missed"
        else:
            status = "Due"
        rows_json.append({
            "due_date":          inst.due_date.isoformat(),
            "member_name":       member.full_name,
            "membership_number": member.membership_number,
            "phone":             member.phone_number,
            "application_ref":   loan.application_ref,
            "officer_name":      officer_name,
            "installment_number": inst.installment_number,
            "amount_due":        due,
            "amount_paid":       paid,
            "balance":           balance,
            "status":            status,
        })
        rows_table.append([
            inst.due_date.isoformat(), member.full_name, member.membership_number, member.phone_number,
            loan.application_ref, officer_name, inst.installment_number,
            float(due), float(paid), float(balance), status,
        ])

    title = "Expected Collections"
    sub = f"Instalments due {_subtitle(start, end)} · paid as at {today:%d %b %Y}"
    if fmt == "excel":
        return _excel_response(
            title=title, subtitle=sub, headers=_EXPECTED_HEADERS, rows=rows_table,
            filename="expected_collections", numeric_cols=_EXPECTED_NUMERIC,
        )
    if fmt == "pdf":
        if rows_table:
            rows_table.append(["Total", "", "", "", "", "", "",
                               sum(r[7] for r in rows_table), sum(r[8] for r in rows_table),
                               sum(r[9] for r in rows_table), ""])
        return _pdf_response(
            title=title, subtitle=sub, headers=_EXPECTED_HEADERS, rows=rows_table,
            filename="expected_collections", total_row=bool(rows_table),
        )
    return Response(rows_json)


# ── ENDPOINT 3 — Arrears ──────────────────────────────────────────────────────

_ARREARS_HEADERS = [
    "Client Name", "Membership #", "Phone", "Application Ref", "Product",
    "Principal", "Outstanding", "Due Date", "Days Overdue",
    "Amount Overdue", "Last Payment", "Penalty", "PAR Bucket",
]

_ARREARS_NUMERIC = {6, 7, 9, 10, 12}


def _par_bucket(days: int) -> str:
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


class ArrearsReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", ("arrears", "overview")), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        fmt = request.query_params.get("format", "json")
        today = tenant_localdate()
        from settings.utils import counts_due_date, days_past_due
        inclusive = counts_due_date()

        qs = (
            LoanApplication.objects
            .select_related("applicant__tenant_user", "loan_product")
            .annotate(
                amount_overdue_agg=_overdue_amount_subq(today),
                last_payment_date_agg=_last_payment_date_subq(),
            )
            .filter(
                loan_status__in=[
                    LoanApplication.LoanStatus.ACTIVE,
                    LoanApplication.LoanStatus.DISBURSED,
                ],
                due_date__lt=today,
            )
            .order_by("due_date")  # earliest due_date = most days overdue (DESC)
        )
        qs = scope_request(qs, request)

        rows_json = []
        rows_table = []

        for loan in qs:
            member = loan.applicant
            days_overdue = days_past_due(loan.due_date, today, inclusive)
            amount_overdue = _d(loan.amount_overdue_agg)
            last_payment = _date_str(loan.last_payment_date_agg)
            bucket = _par_bucket(days_overdue)

            row_json = {
                "member_name":        member.full_name,
                "membership_number":  member.membership_number,
                "phone":              member.phone_number,
                "application_ref":    loan.application_ref,
                "loan_product_name":  loan.loan_product.name if loan.loan_product else "",
                "principal_amount":   _d(loan.principal_amount),
                "outstanding_balance": _d(loan.outstanding_balance),
                "due_date":           loan.due_date.isoformat(),
                "days_overdue":       days_overdue,
                "amount_overdue":     amount_overdue,
                "last_payment_date":  last_payment or None,
                "loan_penalty":       _d(loan.loan_penalty),
                "par_bucket":         bucket,
            }
            rows_json.append(row_json)

            rows_table.append([
                member.full_name,
                member.membership_number,
                member.phone_number,
                loan.application_ref,
                loan.loan_product.name if loan.loan_product else "",
                float(_d(loan.principal_amount)),
                float(_d(loan.outstanding_balance)),
                loan.due_date.isoformat(),
                days_overdue,
                float(amount_overdue),
                last_payment or "",
                float(_d(loan.loan_penalty)),
                bucket,
            ])

        if fmt == "excel":
            return _excel_response(
                title="Arrears Report",
                subtitle=f"As at {today.strftime('%d %b %Y')}",
                headers=_ARREARS_HEADERS,
                rows=rows_table,
                filename="arrears",
                numeric_cols=_ARREARS_NUMERIC,
            )
        if fmt == "pdf":
            return _pdf_response(
                title="Arrears Report",
                subtitle=f"As at {today.strftime('%d %b %Y')}",
                headers=_ARREARS_HEADERS,
                rows=rows_table,
                filename="arrears",
            )
        return Response(rows_json)


# ── ENDPOINT 4 — Summary Stats ────────────────────────────────────────────────

def _par_sched_amount(qs) -> Decimal:
    """Sum (amount_due + penalty_amount - amount_paid) for a schedule queryset."""
    agg = qs.aggregate(
        total_due=Sum("amount_due"),
        total_penalty=Sum("penalty_amount"),
        total_paid=Sum("amount_paid"),
    )
    return _d(
        (agg["total_due"] or 0)
        + (agg["total_penalty"] or 0)
        - (agg["total_paid"] or 0)
    )


class LoanSummaryReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", ("overview",)), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        fmt = request.query_params.get("format", "json")
        today = tenant_localdate()

        # Loans actually disbursed within the date range
        disbursed_qs = LoanApplication.objects.filter(
            loan_status__in=[
                LoanApplication.LoanStatus.ACTIVE,
                LoanApplication.LoanStatus.DISBURSED,
                LoanApplication.LoanStatus.CLOSED,
            ],
            disbursement_date__isnull=False,
            disbursement_date__date__gte=start_date,
            disbursement_date__date__lte=end_date,
        )
        disbursed_qs = _officer_filter(scope_request(disbursed_qs, request), request, "assigned_officer_id")

        disbursed_agg = disbursed_qs.aggregate(
            total_loans_count=Count("id"),
            total_repayable=Sum("total_repayment"),
            total_margin=Sum(
                ExpressionWrapper(
                    F("loan_yield") + F("legal_fee") + F("processing_fee"),
                    output_field=DjDecimalField(max_digits=14, decimal_places=2),
                )
            ),
        )

        # Total disbursed = net amount actually paid out (principal minus fees for
        # NET-type products), summed from the ledger — the source of truth for money
        # movements. Both manual disbursements (cash/bank) and M-Pesa B2C disbursements
        # write a DISBURSEMENT/DEBIT entry here via GeneralLedgerService.record_disbursement(),
        # so this captures both regardless of how the loan was disbursed. Summing
        # LoanApplication.principal_amount instead would double-count fees that were
        # deducted before payout and never actually left the platform.
        total_disbursed = _d(
            _officer_filter(scope_request(GeneralLedger.objects.filter(
                transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
                entry_type=GeneralLedger.EntryType.DEBIT,
                transaction_date__date__gte=start_date,
                transaction_date__date__lte=end_date,
            ), request, **GL_LOOKUPS), request, "loan_application__assigned_officer_id").aggregate(s=Sum("amount"))["s"]
        )

        # Collections = all repayments received within the date range (any loan, any method)
        total_repaid = _d(
            _officer_filter(scope_request(GeneralLedger.objects.filter(
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
                transaction_date__date__gte=start_date,
                transaction_date__date__lte=end_date,
            ), request, **GL_LOOKUPS), request, "loan_application__assigned_officer_id").aggregate(s=Sum("amount"))["s"]
        )

        # Outstanding = current snapshot of all active/disbursed loans (no date filter)
        outstanding_agg = _officer_filter(scope_request(LoanApplication.objects.filter(
            loan_status__in=[
                LoanApplication.LoanStatus.ACTIVE,
                LoanApplication.LoanStatus.DISBURSED,
            ]
        ), request), request, "assigned_officer_id").aggregate(total_outstanding=Sum("outstanding_balance"))

        # Overdue = loans with at least one unpaid installment past its due date (current snapshot)
        overdue_sched_qs = LoanRepaymentSchedule.objects.filter(
            is_paid=False,
            due_date__lt=today,
            loan__loan_status__in=[
                LoanApplication.LoanStatus.ACTIVE,
                LoanApplication.LoanStatus.DISBURSED,
            ],
        )
        overdue_sched_qs = _officer_filter(scope_request(overdue_sched_qs, request, **SCHEDULE_LOOKUPS),
                                           request, "loan__assigned_officer_id")
        overdue_loan_ids = overdue_sched_qs.values_list("loan_id", flat=True).distinct()
        overdue_agg = LoanApplication.objects.filter(id__in=overdue_loan_ids).aggregate(
            overdue_count=Count("id"),
            overdue_amount=Sum("outstanding_balance"),
        )

        # PAR buckets — overdue installment balance per aging band (current snapshot)
        par_30 = _par_sched_amount(
            overdue_sched_qs.filter(due_date__gte=today - timedelta(days=30))
        )
        par_60 = _par_sched_amount(
            overdue_sched_qs.filter(
                due_date__lt=today - timedelta(days=30),
                due_date__gte=today - timedelta(days=60),
            )
        )
        par_90 = _par_sched_amount(
            overdue_sched_qs.filter(due_date__lt=today - timedelta(days=60))
        )

        # Expected vs actual: what fell due in the period (instalments +
        # penalties) and how much of that is paid. The collection rate is
        # measured against this — not against the repayable of loans disbursed
        # in the period, which mixed in payments on older loans and ran past 100%.
        expected = _expected_totals(_expected_schedule(request, start_date, end_date))

        data = {
            "total_loans_count":  disbursed_agg["total_loans_count"] or 0,
            "total_disbursed":    total_disbursed,
            "total_repaid":       total_repaid,
            "total_outstanding":  _d(outstanding_agg["total_outstanding"]),
            "total_margin":       _d(disbursed_agg["total_margin"]),
            "overdue_count":      overdue_agg["overdue_count"] or 0,
            "overdue_amount":     _d(overdue_agg["overdue_amount"]),
            "collection_rate":    expected["expected_rate"],
            **expected,
            "par_30":             par_30,
            "par_60":             par_60,
            "par_90":             par_90,
        }

        if fmt in ("excel", "pdf"):
            lines = [
                ("Total disbursed", total_disbursed, f"{data['total_loans_count']} loans"),
                ("Expected collections", expected["expected"],
                 f"Instalments due in the period · {expected['expected_loans']} loans"),
                ("Collected against expected", expected["expected_paid"],
                 f"{expected['expected_rate']}% collection rate"),
                ("Unpaid of expected", expected["expected_balance"], ""),
                ("Total collected", total_repaid, "All repayments received in the period"),
                ("Outstanding", data["total_outstanding"], "Open loans, as at today"),
                ("Margin", data["total_margin"], "Interest + fees on loans disbursed"),
                ("Overdue", data["overdue_amount"], f"{data['overdue_count']} loans"),
                ("PAR 30 (1–30 days overdue)", par_30, ""),
                ("PAR 60 (31–60 days overdue)", par_60, ""),
                ("PAR 90 (60+ days overdue)", par_90, ""),
            ]
            headers = ["Measure", f"Amount ({_currency()})", "Note"]
            sub = _subtitle(start_date, end_date)
            if fmt == "excel":
                return _excel_response(
                    title="Portfolio Overview", subtitle=sub, headers=headers,
                    rows=[[m, float(a), n] for m, a, n in lines],
                    filename="portfolio_overview", numeric_cols={2}, total_row=False,
                )
            return _pdf_response(
                title="Portfolio Overview", subtitle=sub, headers=headers,
                rows=[[m, f"{a:,.2f}", n] for m, a, n in lines],
                filename="portfolio_overview", total_row=False,
            )
        return Response(data)
