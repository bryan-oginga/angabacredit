"""
Payslip and P9 PDFs, in the organisation's letterhead (lendpoint.pdf).

    payslip_pdf(payslip)          one month's payslip
    p9_rows(employee, year)       the P9 figures, month by month, from paid payrolls only
    p9_pdf(employee, year)        KRA P9 tax deduction card the employee files their return with
"""
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from lendpoint.pdf import brand
from lendpoint.pdf.reportlab_kit import (
    content_width, data_table_style, footer_canvas, letterhead, page_margins, section, styles,
)

ZERO = Decimal("0.00")


def _m(v) -> str:
    return f"{Decimal(v or 0):,.2f}"


def gross_taxable(p) -> Decimal:
    """Basic + taxable earnings on a payslip (gross pay less reimbursements)."""
    return p.basic_pay + sum((Decimal(e["amount"]) for e in p.earnings if e.get("taxable", True)), ZERO)


def _employer_lines(kenya=True):
    from payroll.models import PayrollSettings
    s = PayrollSettings.get()
    out = []
    if s.employer_kra_pin:
        out.append(f"Employer {'PIN' if kenya else 'tax ID'}: {escape(s.employer_kra_pin)}")
    return out, s


def _two_col(rows, width):
    """A small label/value block with hairlines (no head row)."""
    from reportlab.lib import colors
    st = styles()
    data = [[Paragraph(escape(k), st["small"]), Paragraph(escape(str(v or "—")), st["cell"])] for k, v in rows]
    t = Table(data, colWidths=[width * 0.38, width * 0.62], hAlign="LEFT")
    t.setStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(brand.BORDER)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ])
    return t


def payslip_pdf(p) -> bytes:
    from payroll.services.payroll_service import kenya_rules, money_symbol
    # A payslip worked out under the organisation's own deductions shows those, wherever it is now.
    kenya = kenya_rules() and not p.statutory_lines
    sym = money_symbol()
    lh = brand.tenant_letterhead()
    employer_lines, settings = _employer_lines(kenya)
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, **page_margins(), title=f"Payslip {p.employee_name} {p.run.period:%B %Y}")
    width = content_width(doc)
    st = styles()

    meta = [f"<b>{p.run.period:%B %Y}</b>"] + employer_lines
    if p.run.pay_date:
        meta.append(f"Paid {p.run.pay_date:%d %b %Y}")
    story = letterhead(lh, "Payslip", meta, doc.width)

    half = (width - 6 * mm) / 2
    left = _two_col([
        ("Name", p.employee_name), ("Employee no.", p.employee_no), ("Job title", p.job_title),
        ("Department", p.department),
    ], half)
    right = _two_col([
        ("KRA PIN", p.kra_pin), ("ID number", p.national_id), ("NSSF no.", p.nssf_no), ("SHIF no.", p.shif_no),
    ] if kenya else [
        ("Tax ID", p.kra_pin), ("ID number", p.national_id), ("Social security no.", p.nssf_no),
    ], half)
    story.append(Table([[left, right]], colWidths=[half + 6 * mm, half], hAlign="LEFT",
                       style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))

    # Earnings
    story.append(section("Earnings"))
    basic_label = "Basic salary"
    if p.days_worked and p.days_worked < p.days_in_period:
        basic_label += f" ({p.days_worked} of {p.days_in_period} days)"
    rows = [["Item", f"Amount ({sym})"], [basic_label, _m(p.basic_pay)]]
    rows += [[e["name"] + ("" if e.get("taxable", True) else " (not taxed)"), _m(e["amount"])] for e in p.earnings]
    rows.append(["Gross pay", _m(p.gross_pay)])
    t = Table(rows, colWidths=[width * 0.7, width * 0.3], hAlign="LEFT")
    t.setStyle(data_table_style(len(rows), numeric_cols=(1,), total_row=True, lh=lh, padding=3))
    story.append(t)

    # Deductions
    story.append(section("Deductions"))
    rows = [["Item", f"Amount ({sym})"]]
    statutory = [
        ("NSSF", p.nssf_employee), ("SHIF", p.shif), ("Housing levy", p.housing_levy),
        ("PAYE", p.paye), ("Withholding tax (5%)", p.withholding_tax),
    ] + [(ln["name"], Decimal(ln["employee"])) for ln in (p.statutory_lines or [])]
    rows += [[k, _m(v)] for k, v in statutory if v]
    rows += [[d["name"] + (f" ({d['loan_ref']})" if d.get("loan_ref") else ""), _m(d["amount"])] for d in p.deductions]
    rows.append(["Total deductions", _m(p.total_deductions)])
    t = Table(rows, colWidths=[width * 0.7, width * 0.3], hAlign="LEFT")
    t.setStyle(data_table_style(len(rows), numeric_cols=(1,), total_row=True, lh=lh, padding=3))
    story.append(t)

    story.append(Spacer(1, 4 * mm))
    net = Table([["NET PAY", f"{sym} {_m(p.net_pay)}"]], colWidths=[width * 0.7, width * 0.3], hAlign="LEFT")
    net_style = data_table_style(1, numeric_cols=(1,), padding=5, lh=lh)
    net_style.add("FONTSIZE", (0, 0), (-1, -1), 11)
    net.setStyle(net_style)
    story.append(net)

    # Tax workings (Kenya)
    if kenya and (p.paye or p.tax_charged):
        story.append(section("How PAYE was worked out"))
        rows = [["", sym],
                ["Gross taxable pay", _m(gross_taxable(p))],
                ["Less NSSF & pension", _m(p.pension_relief)],
                ["Less SHIF", _m(p.shif)],
                ["Less housing levy", _m(p.housing_levy)],
                ["Taxable pay", _m(p.taxable_pay)],
                ["Tax charged", _m(p.tax_charged)],
                ["Less personal relief", _m(p.personal_relief)],
                ["PAYE", _m(p.paye)]]
        t = Table(rows, colWidths=[width * 0.7, width * 0.3], hAlign="LEFT")
        t.setStyle(data_table_style(len(rows), numeric_cols=(1,), total_row=True, lh=lh, font_size=7.4, padding=2))
        story.append(t)

    if settings.payslip_note:
        story += [Spacer(1, 5 * mm), Paragraph(escape(settings.payslip_note), st["small"])]

    doc.build(story, canvasmaker=footer_canvas(lh, "Computer-generated payslip. No signature needed.",
                                               side=doc.leftMargin))
    return buf.getvalue()


# ─── P9 ──────────────────────────────────────────────────────────────────────

P9_COLUMNS = [
    ("month", "Month"),
    ("basic", "Basic salary"),
    ("benefits", "Allowances & benefits"),
    ("gross", "Gross pay"),
    ("pension", "NSSF & pension (E)"),
    ("shif", "SHIF"),
    ("levy", "Housing levy"),
    ("chargeable", "Chargeable pay"),
    ("tax", "Tax charged"),
    ("relief", "Personal relief"),
    ("paye", "PAYE"),
]


def p9_rows(employee, year):
    """One row per month of `year` the employee was paid in a PAID payroll, plus a totals dict."""
    from payroll.models import PayrollRun, Payslip
    slips = (Payslip.objects.filter(employee=employee, run__status=PayrollRun.Status.PAID, run__period__year=year)
             .select_related("run").order_by("run__period"))
    by_month = {}
    for p in slips:
        m = p.run.period.month
        row = by_month.setdefault(m, {k: ZERO for k, _ in P9_COLUMNS[1:]})
        gross = gross_taxable(p)
        row["basic"] += p.basic_pay
        row["benefits"] += gross - p.basic_pay
        row["gross"] += gross
        row["pension"] += p.pension_relief
        row["shif"] += p.shif
        row["levy"] += p.housing_levy
        row["chargeable"] += p.taxable_pay
        row["tax"] += p.tax_charged
        row["relief"] += p.personal_relief
        row["paye"] += p.paye
    import calendar
    rows = [{"month": calendar.month_name[m], **vals} for m, vals in sorted(by_month.items())]
    totals = {k: sum((r[k] for r in rows), ZERO) for k, _ in P9_COLUMNS[1:]}
    return rows, totals


def p9_pdf(employee, year) -> bytes:
    lh = brand.tenant_letterhead()
    employer_lines, _ = _employer_lines()
    rows, totals = p9_rows(employee, year)

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), **page_margins(), title=f"P9 {employee.full_name} {year}")
    width = content_width(doc)
    st = styles()
    story = letterhead(lh, f"P9 tax deduction card {year}",
                       [f"<b>{escape(employee.full_name)}</b>", f"Employee PIN: {escape(employee.kra_pin or '—')}",
                        *employer_lines], doc.width)

    right = st["head"].clone("p9_head_r", alignment=2)
    head = [Paragraph(label, st["head"] if i == 0 else right) for i, (_, label) in enumerate(P9_COLUMNS)]
    data = [head]
    for r in rows:
        data.append([r["month"]] + [_m(r[k]) for k, _ in P9_COLUMNS[1:]])
    data.append(["Total"] + [_m(totals[k]) for k, _ in P9_COLUMNS[1:]])
    first = 26 * mm
    rest = (width - first) / (len(P9_COLUMNS) - 1)
    t = Table(data, colWidths=[first] + [rest] * (len(P9_COLUMNS) - 1), hAlign="LEFT", repeatRows=1)
    t.setStyle(data_table_style(len(data), numeric_cols=range(1, len(P9_COLUMNS)), total_row=True, lh=lh))
    story.append(t)
    story += [
        Spacer(1, 5 * mm),
        Paragraph(
            "Chargeable pay is gross pay less NSSF and pension (up to KSh 30,000 a month), SHIF and the "
            "Affordable Housing Levy. Use the totals on this card to file your annual return on iTax.",
            st["small"]),
    ]
    if not rows:
        story.append(Paragraph(f"No paid payroll for {escape(employee.full_name)} in {year}.", st["body"]))

    doc.build(story, canvasmaker=footer_canvas(lh, "Issued from the employer's payroll records.", side=doc.leftMargin))
    return buf.getvalue()
