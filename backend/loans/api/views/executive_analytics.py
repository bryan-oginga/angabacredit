"""
GET /api/v1/loans/reports/executive/?officer_id=&branch_id=&format=json|pdf

Executive Analytics (loans.services.executive_analytics): JSON for the page,
or a portrait A4 document with charts — KPI summary, what is owed by
component, monthly cohorts, status, officers / branches / products / clients,
schedule completion, PAR, loan cycles, the loan register and definitions —
on the organisation's letterhead and in its colours.

Charts use the organisation's brand colours (principal in its primary,
interest in its secondary, fees a tint of the primary); orange and red are
kept for penalties and overdue. Every chart sits beside a table or legend with
its figures, so no value depends on colour alone. Portrait pages for the
summary and charts, landscape for the wide tables.
"""
import io
from datetime import date
from xml.sax.saxutils import escape

from django.http import FileResponse
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.views.loan_reports import (
    _currency, _excel_response, _ExcelRenderer, _generated_at, _log_export, _org_name, _PDFRenderer,
)
from loans.services import executive_analytics as ea
from settings.models.tenant_features import TenantFeatures
from tenant_accounts.permissions.base import CanExportReport, can

INK, MUTED_INK, GRID = "#0B0B0B", "#52514E", "#E4E7E5"


def _money(v):
    return f"{v:,.2f}"


def _short(v):
    v = float(v or 0)
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"{v / div:.1f}{suffix}".replace(".0", "")
    return f"{v:,.0f}"


# ── Charts (reportlab.graphics) ───────────────────────────────────────────────

def _donut(slices, size, centre):
    """slices: [(label, value, hex)]. A ring with a 2pt gap between segments and the total in the middle."""
    from reportlab.graphics.charts.doughnut import Doughnut
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors

    dwg = Drawing(size, size)
    live = [(lbl, float(v), c) for lbl, v, c in slices if v and float(v) > 0]
    if not live:
        dwg.add(String(size / 2, size / 2, "No data", textAnchor="middle", fontSize=8, fillColor=colors.HexColor(MUTED_INK)))
        return dwg
    ring = Doughnut()
    ring.x = ring.y = 2
    ring.width = ring.height = size - 4
    ring.data = [v for _, v, _ in live]
    ring.labels = None
    ring.innerRadiusFraction = 0.62
    ring.slices.strokeColor = colors.white
    ring.slices.strokeWidth = 2
    for i, (_, _, c) in enumerate(live):
        ring.slices[i].fillColor = colors.HexColor(c)
    dwg.add(ring)
    dwg.add(String(size / 2, size / 2 - 4, centre, textAnchor="middle", fontName="Helvetica-Bold", fontSize=10,
                   fillColor=colors.HexColor(INK)))
    return dwg


def _axis_style(axis):
    from reportlab.lib import colors
    axis.labels.fontName = "Helvetica"
    axis.labels.fontSize = 6.5
    axis.labels.fillColor = colors.HexColor(MUTED_INK)
    axis.strokeColor = colors.HexColor(GRID)


def _bars(categories, series, width, height, horizontal=False, stacked=False, end_labels=None):
    """
    series: [(key, values, hex)]. Thin bars on a recessive grid, values on one
    axis from zero. end_labels: one text per category, printed at the end of
    its bar (the bar's total).
    """
    from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors

    dwg = Drawing(width, height)
    chart = HorizontalBarChart() if horizontal else VerticalBarChart()
    label_room = 92 if horizontal else 0
    chart.x, chart.y = (label_room + 4, 14) if horizontal else (34, 18)
    chart.width = width - chart.x - 10
    chart.height = height - chart.y - 6
    chart.data = [[float(v or 0) for v in values] for _, values, _ in series] or [[0]]
    chart.categoryAxis.categoryNames = [c if len(c) <= 18 else c[:17] + "…" for c in categories] or [""]
    if stacked:
        chart.categoryAxis.style = "stacked"
    chart.valueAxis.valueMin = 0
    chart.valueAxis.labelTextFormat = _short
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = colors.HexColor(GRID)
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.valueAxis.visibleAxis = False
    _axis_style(chart.valueAxis)
    _axis_style(chart.categoryAxis)
    chart.categoryAxis.visibleTicks = False
    chart.barSpacing = 1.5
    chart.groupSpacing = 6
    chart.bars.strokeColor = colors.white
    chart.bars.strokeWidth = 1.2 if stacked else 0
    for i, (_, _, c) in enumerate(series):
        chart.bars[i].fillColor = colors.HexColor(c)
    if end_labels:
        from reportlab.graphics.shapes import String
        totals = [sum(v[i] for v in chart.data) for i in range(len(chart.categoryAxis.categoryNames))]
        top = max(totals or [0]) or 1
        chart.valueAxis.valueMax = top * (1.22 if horizontal else 1.15)
        span, n = chart.valueAxis.valueMax, len(totals)
        for i, (t, text) in enumerate(zip(totals, end_labels)):
            if horizontal:
                x = chart.x + chart.width * t / span + 3
                y = chart.y + (i + 0.5) * chart.height / n - 2.2
                dwg.add(String(x, y, text, fontName="Helvetica", fontSize=6.5, fillColor=colors.HexColor(MUTED_INK)))
            else:
                x = chart.x + (i + 0.5) * chart.width / n
                y = chart.y + chart.height * t / span + 3
                dwg.add(String(x, y, text, fontName="Helvetica", fontSize=6.5, textAnchor="middle",
                               fillColor=colors.HexColor(MUTED_INK)))
    dwg.add(chart)
    return dwg


# ── PDF ──────────────────────────────────────────────────────────────────────

def _pdf(data, request):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        BaseDocTemplate, CondPageBreak, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
        Spacer, Table,
    )

    from lendpoint.pdf import brand
    from lendpoint.pdf.reportlab_kit import _colors, data_table_style, footer_canvas, letterhead, styles

    lh = brand.tenant_letterhead(_org_name())
    primary, _, on_primary = _colors(lh)
    hexp = brand.hex6(lh.get("primary"), brand.GREEN)
    st = styles()
    cur = _currency()
    generated = _generated_at()
    side = 14 * mm

    buf = io.BytesIO()
    # Portrait for the summary, charts and rankings; landscape from the wide
    # tables on (PAR by group, the register, per-loan components) so their
    # columns get room instead of being squeezed.
    portrait, wide_page = A4, landscape(A4)
    doc = BaseDocTemplate(buf, pagesize=portrait, leftMargin=side, rightMargin=side, topMargin=side,
                          bottomMargin=22 * mm, title=f"{lh['name']} Executive Analytics", author=brand.PLATFORM_NAME)

    def frame(size):
        return Frame(side, 22 * mm, size[0] - 2 * side, size[1] - side - 22 * mm, id="body")

    doc.addPageTemplates([PageTemplate(id="portrait", frames=[frame(portrait)], pagesize=portrait),
                          PageTemplate(id="landscape", frames=[frame(wide_page)], pagesize=wide_page)])
    W = doc.width - 12  # inside the frame padding; widened when the landscape pages start
    WL = wide_page[0] - 2 * side - 12

    # Chart colours from the organisation's brand (Settings → Branding); orange
    # and red are kept for what needs attention (penalties, overdue).
    second = brand.hex6(lh.get("secondary"), brand.LIME)
    SERIES = {"principal": hexp, "interest": second, "fees": brand.tint(hexp, 0.45), "penalties": "#EB6834"}
    STATUS = {"Current": hexp, "Overdue": "#D03B3B", "Overpaid": second}

    h1 = st["h2"].clone("ea_h1", fontSize=13, leading=16, textColor=primary, spaceBefore=14, spaceAfter=2)
    lead = st["small"].clone("ea_lead", fontSize=8, leading=11, spaceAfter=6)
    note = st["small"].clone("ea_note", fontSize=7, leading=9.5, textColor=colors.HexColor(MUTED_INK))
    cell = st["cell"].clone("ea_cell", fontSize=7, leading=9)
    cell_r = cell.clone("ea_cell_r", alignment=2)
    bold = cell.clone("ea_bold", fontName="Helvetica-Bold", textColor=primary)
    bold_r = bold.clone("ea_bold_r", alignment=2)
    head = st["head"].clone("ea_head", fontSize=7, leading=9, textColor=on_primary)
    head_r = head.clone("ea_head_r", alignment=2)

    def table(headers, rows, widths, numeric=(), total=None, font=7.0):
        """widths as shares of the page width; numeric = column indexes; total = a last row in bold."""
        size = dict(fontSize=font, leading=font + 2)
        c, cr = cell.clone(f"ea_c{font}", **size), cell_r.clone(f"ea_cr{font}", **size)
        b, br = bold.clone(f"ea_b{font}", **size), bold_r.clone(f"ea_br{font}", **size)
        h, hr = head.clone(f"ea_h{font}", **size), head_r.clone(f"ea_hr{font}", **size)
        data_rows = [[Paragraph(escape(str(v)), hr if i in numeric else h) for i, v in enumerate(headers)]]
        for r in rows:
            data_rows.append([Paragraph(escape(str(v)), cr if i in numeric else c) for i, v in enumerate(r)])
        if total:
            data_rows.append([Paragraph(escape(str(v)), br if i in numeric else b) for i, v in enumerate(total)])
        t = Table(data_rows, colWidths=[W * w for w in widths], repeatRows=1, hAlign="CENTER")
        t.setStyle(data_table_style(len(data_rows), font_size=font, numeric_cols=numeric, total_row=bool(total),
                                    padding=3, lh=lh))
        if font < 7:
            t.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)])
        return t

    def heading(text, sub=None):
        out = [CondPageBreak(60 * mm), Paragraph(escape(text), h1)]
        if sub:
            out.append(Paragraph(escape(sub), lead))
        return out

    def legend(items, total=None, fmt=None):
        """[(label, value, hex)] → swatch · label · amount (or count) · share rows."""
        fmt = fmt or _money
        from reportlab.graphics.shapes import Drawing, Rect
        rows = []
        if not items:
            return Spacer(1, 1)
        for label, value, c in items:
            sw = Drawing(8, 8)
            sw.add(Rect(0, 0, 8, 8, rx=1.5, ry=1.5, fillColor=colors.HexColor(c), strokeColor=None))
            share = f"{(value / total * 100):.1f}%" if total else ""
            rows.append([sw, Paragraph(escape(label), cell), Paragraph(fmt(value), cell_r),
                         Paragraph(share, cell_r)])
        t = Table(rows, colWidths=[12, 70, 72, 40], hAlign="LEFT")
        t.setStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 2)])
        return t

    def beside(chart, right, chart_w):
        t = Table([[chart, right]], colWidths=[chart_w, W - chart_w], hAlign="LEFT")
        t.setStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])
        return t

    k, total = data["kpis"], data["total"]
    story = letterhead(lh, "Executive Analytics",
                       [f"Open loan book as at {data['as_of']:%d %b %Y}", f"Amounts in {escape(cur)}"], doc.width)

    footer = footer_canvas(lh, f"Confidential  ·  generated {generated}", side=side,
                           centre=f"Executive Analytics  ·  as at {data['as_of']:%d %b %Y}",
                           running_head=f"EXECUTIVE ANALYTICS  ·  as at {data['as_of']:%d %b %Y}")
    if not k["loans"]:
        # Nothing open (or nothing in this branch/officer scope): a one-page
        # document that says so, rather than empty charts.
        f = data["filters"]
        story += heading("No open loans", "There are no active or disbursed loans to analyse in this scope.")
        story.append(Paragraph(escape(f"Filters: branch — {f['branch']}; loan officer — {f['officer']}. "
                                      f"Scope: {f['scope']}"), note))
        doc.build(story, canvasmaker=footer)
        buf.seek(0)
        return buf

    # ── Executive summary ──
    def tile(label, value, accent=False):
        lbl = st["small"].clone("ea_tl", fontSize=7.5, textColor=colors.white if accent else colors.HexColor(MUTED_INK))
        val = st["name"].clone("ea_tv", fontSize=13, leading=16, textColor=colors.white if accent else primary)
        t = Table([[Paragraph(escape(label), lbl)], [Paragraph(escape(value), val)]], colWidths=[W / 3 - 6])
        bg = primary if accent else colors.HexColor(brand.tint(hexp, 0.06))
        t.setStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (0, 0), 7), ("BOTTOMPADDING", (0, -1), (-1, -1), 7)])
        return t

    tiles = [
        [tile("Open loans", f"{k['loans']:,}"), tile("Recorded principal", _money(k["recorded"]), accent=True),
         tile("Outstanding (P+I+F+Pen)", _money(k["outstanding"]))],
        [tile("Overdue (P+I+F+Pen)", _money(k["overdue"])), tile("PAR 30 (principal)", f"{k['par30_pct']}%"),
         tile("Schedule completion", f"{k['completion_pct']}%")],
    ]
    grid = Table(tiles, colWidths=[W / 3] * 3, hAlign="CENTER")
    grid.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                   ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)])
    f = data["filters"]
    story += heading("Executive summary", f"{k['loans']:,} open loans · {k['overdue_loans']:,} with a missed instalment")
    story += [grid, Spacer(1, 4)]
    story.append(Paragraph(escape(f"Filters: branch — {f['branch']}; loan officer — {f['officer']}. "
                                  f"Scope: {f['scope']}"), note))
    covered = total["covered"]
    story.append(Paragraph(escape(f"Coverage: {covered:,} of {total['loans']:,} loans have a repayment schedule. "
                                  f"All amounts in {cur}."), note))
    if data["highlight"]:
        story.append(Paragraph(escape(data["highlight"] + " Rankings describe the book, not staff performance."), lead))

    # ── What is owed ──
    story += heading("Financial composition",
                     "Scheduled, paid and outstanding are separate bases — read across, not down.")
    comp = data["composition"]
    story.append(table(
        ["Basis", "Principal", "Interest", "Fees", "Penalties", "Total"],
        [[c["basis"], *[_money(c[p]) for p in ea.PARTS], _money(sum((c[p] for p in ea.PARTS), ea.ZERO))] for c in comp],
        [0.2, 0.16, 0.16, 0.16, 0.16, 0.16], numeric=(1, 2, 3, 4, 5)))
    if data["reconciliation"]:
        story.append(Paragraph(escape("Reconciliation note: " + data["reconciliation"]), note))
    owed = [(p.capitalize(), float(total[f"out_{p}"]), SERIES[p]) for p in ea.PARTS]
    story += [Spacer(1, 6), beside(_donut(owed, 120, _short(total["outstanding"])),
                                    legend(owed, float(total["outstanding"])), 140),
              Paragraph("Outstanding by component: principal, interest, unpaid fees and penalties. Paid amounts are "
                        "split the way payments are applied — penalty, fees, interest, then principal.", note)]

    # ── Monthly cohorts ──
    months = data["monthly"]
    if months:
        story += heading("Monthly activity", "Recorded principal of today's open loans, by the month they were released.")
        story.append(_bars([m["name"] for m in months], [("principal", [m["recorded"] for m in months],
                                                         SERIES["principal"])], W, 140))
        story.append(table(
            ["Release month", "Loans", "Recorded principal"],
            [[m["name"], m["loans"], _money(m["recorded"])] for m in months],
            [0.4, 0.25, 0.35], numeric=(1, 2)))
        story.append(Paragraph("A distribution of the open loans by release month — not a history of past balances.",
                               note))
        story += heading("Component trends", "What each month's loans still owe today, split by component.")
        story.append(_bars([m["name"] for m in months],
                           [(p, [m[f"out_{p}"] for m in months], SERIES[p]) for p in ea.PARTS], W, 150, stacked=True))
        story.append(legend([(p.capitalize(), float(total[f"out_{p}"]), SERIES[p]) for p in ea.PARTS],
                            float(total["outstanding"])))
        story.append(table(
            ["Month", "Loans", "Principal O/S", "Interest O/S", "Fees O/S", "Penalties O/S"],
            [[m["name"], m["loans"], *[_money(m[f"out_{p}"]) for p in ea.PARTS]] for m in months],
            [0.16, 0.1, 0.185, 0.185, 0.185, 0.185], numeric=(1, 2, 3, 4, 5)))

    # ── Status ──
    stat = [(s["name"], s["loans"], STATUS.get(s["name"], SERIES["principal"])) for s in data["status"]]
    story.append(KeepTogether(heading(
        "Portfolio composition",
        "Loans by status. Current: no instalment missed. Overdue: an instalment past due and unpaid. "
        "Overpaid: paid more than the loan owed.") + [
        beside(_donut(stat, 110, f"{k['loans']:,} loans"),
               legend([(l, v, c) for l, v, c in stat], float(k["loans"] or 0), fmt=lambda v: f"{int(v):,} loans"),
               130),
        table(
            ["Status", "Loans", "Share", "Principal O/S", "Interest O/S", "Fees O/S", "Penalties O/S"],
            [[s["name"], s["loans"], f"{s['share']}%", *[_money(s[f"out_{p}"]) for p in ea.PARTS]]
             for s in data["status"]],
            [0.16, 0.09, 0.09, 0.165, 0.165, 0.165, 0.165], numeric=(1, 2, 3, 4, 5, 6))]))

    # ── Officers / branches / products / clients ──
    def ranked(title, rows, label, count, limit=None):
        if not rows:
            return
        story.extend(heading(title, "Ranked by recorded principal. Bars show what is still owed, by component "
                                    "(total at the end). Exposure, not a performance score."))
        top = rows[:min(limit or 8, 8)]
        story.append(_bars([r["name"] for r in reversed(top)],
                           [(p, [r[f"out_{p}"] for r in reversed(top)], SERIES[p]) for p in ea.PARTS],
                           W, 22 + 18 * len(top), horizontal=True, stacked=True,
                           end_labels=[_money(r["outstanding"]) for r in reversed(top)]))
        story.append(legend([(p.capitalize(), float(sum((r[f"out_{p}"] for r in rows), ea.ZERO)), SERIES[p])
                             for p in ea.PARTS]))
        shown = rows[:limit] if limit else rows
        story.append(table(
            ["#", label, "Loans", "Recorded principal", "Principal O/S", "Interest O/S", "Fees O/S", "Penalties O/S",
             "Completion"],
            [[i, r["name"], r["loans"], _money(r["recorded"]), _money(r["out_principal"]), _money(r["out_interest"]),
              _money(r["out_fees"]), _money(r["out_penalties"]), f"{r['completion_pct']}%"]
             for i, r in enumerate(shown, 1)],
            [0.04, 0.19, 0.07, 0.13, 0.12, 0.11, 0.11, 0.11, 0.12], numeric=(0, 2, 3, 4, 5, 6, 7, 8)))
        story.append(Paragraph(escape(f"Top {len(shown)} of {count} {label.lower()} group"
                                      f"{'s' if count != 1 else ''}. Loans with no {label.lower()} sit under "
                                      "Unassigned."), note))

    g = data["group_counts"]
    ranked("Top loan officers", data["officers"], "Officer", g["officers"])
    ranked("Top branches", data["branches"], "Branch", g["branches"])
    ranked("Top products", data["products"], "Product", g["products"])
    ranked("Top clients", data["clients"], "Client", g["clients"], limit=10)

    # ── Schedule completion ──
    story += heading("Schedule completion",
                     f"{total['completion_pct']}% completed: {total['completed']:,} of {total['due_instalments']:,} "
                     f"instalments due before today are paid. Coverage: {covered:,} of {total['loans']:,} loans. "
                     "Shows completion, not whether payments were on time.")
    for label, rows in (("Branch", data["branches"]), ("Officer", data["officers"]), ("Product", data["products"])):
        story.append(KeepTogether([table(
            [label, "Loans", "Covered", "Completed", "Due instalments", "Completion"],
            [[r["name"], r["loans"], r["covered"], f"{r['completed']:,}", f"{r['due_instalments']:,}",
              f"{r['completion_pct']}%"] for r in sorted(rows, key=lambda r: -r["completion_pct"])],
            [0.32, 0.11, 0.11, 0.15, 0.17, 0.14], numeric=(1, 2, 3, 4, 5)), Spacer(1, 6)]))

    # ── PAR ──
    story += heading("Portfolio at risk (PAR)",
                     "Whole loans with an instalment at least N days overdue, against the open book in the same "
                     "branch/officer scope.")
    story.append(table(
        ["Threshold", "At-risk / open loans", "Count %", "Principal at risk", "Principal PAR", "P+I+F+Pen at risk",
         "Full PAR"],
        [[f"PAR {d}", f"{total[f'par{d}_loans']} / {total['loans']}", f"{total[f'par{d}_count_pct']}%",
          _money(total[f"par{d}_principal"]), f"{total[f'par{d}_principal_pct']}%",
          _money(total[f"par{d}_full"]), f"{total[f'par{d}_full_pct']}%"] for d in ea.PAR_DAYS],
        [0.11, 0.15, 0.1, 0.17, 0.13, 0.19, 0.15], numeric=(2, 3, 4, 5, 6)))
    story.append(Paragraph(escape("Risk summary: " + data["risk_summary"]), lead))
    story.append(Paragraph(
        "PAR 1 counts any overdue balance; PAR 30/60/90 count loans at least that many days past their oldest unpaid "
        "instalment. Principal PAR = at-risk principal ÷ open principal. Full PAR = at-risk principal + interest + "
        "fees + penalties ÷ the same for the open book. Count % = at-risk loans ÷ open loans.", note))

    def par_by(label, rows):
        story.extend(heading(f"PAR by {label.lower()}", "At-risk amounts by component (PAR 1), and PAR 1 / PAR 30 "
                                                        "on principal and on the full balance."))
        story.append(table(
            [label, "At risk / open", "Principal", "Interest", "Fees", "Penalties", "PAR 1 P / full",
             "PAR 30 loans", "PAR 30 P / full"],
            [[r["name"], f"{r['par1_loans']}/{r['loans']}", _money(r["par1_principal"]), _money(r["par1_interest"]),
              _money(r["par1_fees"]), _money(r["par1_penalties"]),
              f"{r['par1_principal_pct']}% / {r['par1_full_pct']}%", r["par30_loans"],
              f"{r['par30_principal_pct']}% / {r['par30_full_pct']}%"] for r in rows],
            [0.15, 0.09, 0.12, 0.1, 0.1, 0.09, 0.13, 0.08, 0.14], numeric=(2, 3, 4, 5, 6, 7, 8)))
        story.append(Spacer(1, 4))
        story.append(table(
            [label, "Open principal", "Open P+I+F+Pen", "PAR 1 loan %", "PAR 30 loan %", "PAR 30 principal at risk",
             "PAR 30 full at risk"],
            [[r["name"], _money(r["out_principal"]), _money(r["outstanding"]), f"{r['par1_count_pct']}%",
              f"{r['par30_count_pct']}%", _money(r["par30_principal"]), _money(r["par30_full"])] for r in rows],
            [0.17, 0.15, 0.15, 0.11, 0.11, 0.16, 0.15], numeric=(1, 2, 3, 4, 5, 6)))

    # ── Notes ──
    story += heading("Interpretation & limitations")
    for text in (
        f"Prepared from the loans you can see at {generated}: {f['scope']} Applied filters are listed on the "
        "summary page. Figures can change after the report is generated.",
        "Outstanding = principal, interest, fees and penalties still unpaid on the repayment schedule. Paid "
        "(allocated) amounts are split the way payments are applied: penalty, then fees, then interest, then "
        "principal. Where a schedule doesn't store the principal/interest split, the loan's own proportions are used.",
        "Overdue and days overdue count from the oldest instalment due before today that is still unpaid. PAR N "
        "takes the whole loan once that instalment is at least N days late. Overpaid loans are those whose own "
        "balance has gone below zero.",
        "Monthly figures group today's open loans by release month; they are not a history of past balances. "
        "Schedule completion shows instalments paid, not whether they were paid on time. Rankings show exposure, "
        "not staff performance or credit quality.",
    ):
        story.append(Paragraph(escape(text), note))
        story.append(Spacer(1, 3))

    story += [NextPageTemplate("landscape"), PageBreak()]
    W = WL
    par_by("Branch", data["branches"])
    par_by("Officer", data["officers"])
    par_by("Product", data["products"])
    story.append(Paragraph(escape(f"Risk as at {data['as_of']:%d %b %Y}. Current PAR, not a history of past PAR."),
                           note))

    # ── Loan cycles ──
    if data["cycles"]:
        story.append(KeepTogether(heading(
            "Loan-cycle analysis", "Each open loan's number in its borrower's history of released loans, by "
                                   "release date: first loan, second, …") + [
            _bars([c["name"] for c in data["cycles"]],
                  [("loans", [c["loans"] for c in data["cycles"]], SERIES["principal"])], W * 0.6, 110,
                  end_labels=[f"{c['loans']:,}" for c in data["cycles"]]),
            table(
                ["Cycle", "Loans", "Principal O/S", "Interest O/S", "Fees O/S", "Penalties O/S", "Completion"],
                [[c["name"], c["loans"], *[_money(c[f"out_{p}"]) for p in ea.PARTS], f"{c['completion_pct']}%"]
                 for c in data["cycles"]],
                [0.13, 0.09, 0.16, 0.16, 0.16, 0.16, 0.14], numeric=(1, 2, 3, 4, 5, 6))]))

    # ── Register ──
    recs = data["records"]
    if recs:
        story += [CondPageBreak(90 * mm)] + heading("Detailed records", f"All {len(recs):,} open loans. Confidential "
                                                                           "customer information.")
        story.append(table(
            ["Loan", "Client", "Product", "Branch / officer", "Cycle", "Status", "Released", "Principal",
             "Outstanding", "Days"],
            [[r["application_ref"], r["member_name"], r["product"], f"{r['branch']} / {r['officer']}", r["cycle"],
              r["status"], r["disbursed"].strftime("%d/%m/%Y") if r["disbursed"] else "—", _money(r["principal"]),
              _money(r["outstanding"]), r["days_overdue"] or ""] for r in recs],
            [0.075, 0.155, 0.115, 0.16, 0.05, 0.07, 0.085, 0.11, 0.12, 0.06], numeric=(4, 7, 8, 9),
            total=["Total", "", "", "", "", "", "", _money(total["recorded"]), _money(total["outstanding"]), ""],
            font=6.3))

        story += [CondPageBreak(90 * mm)] + heading(
            "Loan financial components",
            "Per loan: what is still owed and what has been paid (allocated), by component. Completion = instalments "
            "due before today that are paid.")
        story.append(table(
            ["Loan", "Principal O/S", "Interest O/S", "Fees O/S", "Penalties O/S", "Principal paid", "Interest paid",
             "Fees paid", "Penalties paid", "Completion"],
            [[r["application_ref"], *[_money(r[f"out_{p}"]) for p in ea.PARTS],
              *[_money(r[f"paid_{p}"]) for p in ea.PARTS],
              f"{r['completion_pct']}%" if r["completion_pct"] is not None else "N/A"] for r in recs],
            [0.09, 0.1, 0.1, 0.095, 0.095, 0.1, 0.1, 0.095, 0.1, 0.085], numeric=(1, 2, 3, 4, 5, 6, 7, 8, 9),
            total=["Total", *[_money(total[f"out_{p}"]) for p in ea.PARTS],
                   *[_money(total[f"paid_{p}"]) for p in ea.PARTS], f"{total['completion_pct']}%"],
            font=6.3))
        story.append(Paragraph("N/A: no instalment has fallen due yet.", note))

    doc.build(story, canvasmaker=footer_canvas(
        lh, f"Confidential  ·  generated {generated}", side=side,
        centre=f"Executive Analytics  ·  as at {data['as_of']:%d %b %Y}",
        running_head=f"EXECUTIVE ANALYTICS  ·  as at {data['as_of']:%d %b %Y}"))
    buf.seek(0)
    return buf


class ExecutiveAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("reports", "executive"), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        if not TenantFeatures.for_tenant().is_enabled("reports_advanced"):
            return Response({"detail": "This report isn't included in your current plan."}, status=403)
        data = ea.build(request)
        if request.query_params.get("format") == "pdf":
            buf = _pdf(data, request)
            _log_export("Executive Analytics", f"as at {data['as_of']:%d %b %Y}", "PDF")
            return FileResponse(buf, as_attachment=True, content_type="application/pdf",
                                filename=f"executive_analytics_{date.today():%Y_%m_%d}.pdf")
        if request.query_params.get("format") == "excel":
            return _excel_register(data)
        data["currency"] = _currency()
        return Response(data)


def _excel_register(data):
    """The loan register behind the analytics — one row per open loan — for pivoting in Excel."""
    headers = ["Loan Ref", "Client", "Membership #", "Product", "Branch", "Loan Officer", "Cycle",
               "Disbursed", "Principal", "Paid", "Outstanding", "Overdue", "Days Overdue", "Status"]
    rows = [[
        r["application_ref"], r["member_name"], r["membership_number"], r["product"], r["branch"],
        r["officer"], r["cycle"], r["disbursed"].isoformat() if r["disbursed"] else "",
        float(r["principal"]), float(sum(r[f"paid_{p}"] for p in ea.PARTS)), float(r["outstanding"]),
        float(r["overdue"]), r["days_overdue"], r["status"],
    ] for r in data["records"]]
    return _excel_response(
        title="Executive Analytics", subtitle=f"Open loans as at {data['as_of']:%d %b %Y} · {len(rows)} loans",
        headers=headers, rows=rows, filename="executive_analytics", numeric_cols={9, 10, 11, 12},
    )
