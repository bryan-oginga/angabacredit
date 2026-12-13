"""
Branded Excel / PDF downloads of a list page (clients, loans, …).

    rows = [[...], ...]                      # one list of cell values per record
    xlsx_response(build_xlsx(title, HEADERS, rows, widths), "clients")
    pdf_response(build_pdf(title, HEADERS, rows, widths, meta=[...]), "clients")

Both use the current lender's letterhead/brand colour, so call them inside the
tenant's schema (a request). widths are relative column widths.
"""
import io

from django.http import HttpResponse
from django.utils import timezone

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def build_xlsx(title, headers, rows, widths=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from lendpoint.pdf import brand

    lh = brand.tenant_letterhead(with_logo=False)
    fill = PatternFill("solid", fgColor=brand.hex6(lh.get("primary"), brand.GREEN).lstrip("#"))

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append(row)
    for i, w in enumerate(widths or [], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pdf(title, headers, rows, widths, meta=(), numeric_cols=()):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

    from lendpoint.pdf import brand
    from lendpoint.pdf.reportlab_kit import content_width, data_table_style, footer_canvas, letterhead, styles

    buf = io.BytesIO()
    side = 10 * mm
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=side, rightMargin=side,
                            topMargin=12 * mm, bottomMargin=22 * mm, title=title)
    st = styles()
    cell = st["cell"].clone("export_cell", fontSize=7.5, leading=9.5)
    num = cell.clone("export_num", alignment=2)
    head = st["head"].clone("export_head", fontSize=7.5, leading=9.5)

    rows = list(rows)
    lh = brand.tenant_letterhead()
    exported = timezone.localtime().strftime("%d %b %Y %H:%M")
    story = letterhead(lh, title, [f"{len(rows)} records", f"Exported {exported}", *meta], doc.width)

    esc = lambda v: ("" if v is None else str(v)).replace("&", "&amp;").replace("<", "&lt;")
    data = [[Paragraph(h, head) for h in headers]]
    for row in rows:
        data.append([Paragraph(esc(v), num if i in numeric_cols else cell) for i, v in enumerate(row)])

    table = Table(data, colWidths=[w * content_width(doc) / sum(widths) for w in widths], repeatRows=1, hAlign="LEFT")
    style = data_table_style(len(data), font_size=7.5, numeric_cols=numeric_cols, lh=lh)
    style.add("VALIGN", (0, 0), (-1, -1), "TOP")
    table.setStyle(style)
    story.append(table)
    doc.build(story, canvasmaker=footer_canvas(lh, f"{title} export  ·  {exported}", side=side))
    return buf.getvalue()


def file_response(content, fmt, name):
    """fmt: "pdf" | "xlsx". name: file name without date/extension, e.g. "clients"."""
    stamp = timezone.localtime().strftime("%Y-%m-%d")
    resp = HttpResponse(content, content_type="application/pdf" if fmt == "pdf" else XLSX_TYPE)
    resp["Content-Disposition"] = f'attachment; filename="{name}-{stamp}.{fmt}"'
    return resp


def currency_symbol():
    try:
        from settings.models.localization_settings import LocalizationSettings
        loc = LocalizationSettings.objects.first()
        return loc.get_currency_symbol_display_value() if loc else "KSh"
    except Exception:
        return "KSh"
