"""Excel / PDF exports of the leads list (whatever filters are applied)."""
import io

from django.utils import timezone

HEADERS = ["Organization", "Contact", "Email", "Phone", "Registered", "Status",
           "Workspace", "Source", "Follow-up", "Latest note"]

TENANT_LABEL = {"live": "Live", "deleted": "Deleted", "none": "—"}


def _fmt(dt, with_time=True):
    if not dt:
        return ""
    dt = timezone.localtime(dt)
    return dt.strftime("%d %b %Y %H:%M" if with_time else "%d %b %Y")


def _rows(leads):
    for lead in leads:
        note = lead.events.filter(kind="note").first()
        workspace = lead.subdomain or lead.schema_name
        state = TENANT_LABEL[lead.tenant_state]
        yield [
            lead.organization_name,
            lead.contact_name,
            lead.email,
            lead.phone,
            _fmt(lead.registered_at),
            lead.get_status_display(),
            f"{workspace} ({state})" if workspace else state,
            lead.get_source_display(),
            _fmt(lead.follow_up_at, with_time=False),
            (note.body if note else ""),
        ]


def build_xlsx(leads):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(HEADERS)
    head_fill = PatternFill("solid", fgColor="194335")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center")
    for row in _rows(leads):
        ws.append(row)

    widths = [28, 22, 30, 16, 18, 13, 26, 15, 13, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2, min_col=10, max_col=10):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pdf(leads):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

    from lendpoint.pdf import brand
    from lendpoint.pdf.reportlab_kit import content_width, data_table_style, footer_canvas, letterhead, styles

    buf = io.BytesIO()
    side = 10 * mm
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=side, rightMargin=side,
                            topMargin=12 * mm, bottomMargin=22 * mm, title=f"{brand.PLATFORM_NAME} leads")
    st = styles()
    cell = st["cell"].clone("lead_cell", fontSize=7.5, leading=9.5)
    head = st["head"].clone("lead_head", fontSize=7.5, leading=9.5)

    leads = list(leads)
    lh = brand.platform_letterhead()
    exported = _fmt(timezone.now())
    story = letterhead(lh, "Leads", [f"{len(leads)} leads", f"Exported {exported}"], doc.width)
    data = [[Paragraph(h, head) for h in HEADERS]]
    for row in _rows(leads):
        data.append([Paragraph((str(v) or "").replace("&", "&amp;").replace("<", "&lt;"), cell) for v in row])

    widths = [36, 26, 44, 28, 25, 18, 32, 18, 18, 47]
    table = Table(data, colWidths=[w * content_width(doc) / sum(widths) for w in widths], repeatRows=1, hAlign="LEFT")
    style = data_table_style(len(data), font_size=7.5)
    style.add("VALIGN", (0, 0), (-1, -1), "TOP")
    table.setStyle(style)
    story.append(table)
    doc.build(story, canvasmaker=footer_canvas(lh, f"Leads export  ·  {exported}", side=side))
    return buf.getvalue()
