"""Excel / PDF exports of the loan applications list (the rows filtered on screen)."""
from django.utils import timezone

from lendpoint.common import table_export

HEADERS = ["Ref", "Client", "Phone", "Product", "Principal", "Rate %", "Total repayment", "Outstanding",
           "Status", "Sub-status", "Branch", "Officer", "Applied", "Disbursed", "Due"]
XLSX_WIDTHS = [14, 26, 15, 20, 14, 8, 16, 14, 12, 14, 16, 20, 12, 12, 12]
PDF_WIDTHS = [17, 30, 20, 24, 18, 9, 19, 18, 14, 16, 18, 22, 15, 15, 15]
MONEY_COLS = (4, 6, 7)


def _date(v):
    if not v:
        return ""
    if hasattr(v, "hour"):
        v = timezone.localtime(v)
    return v.strftime("%d %b %Y")


def _status(loan):
    return "Active" if loan.loan_status == "Disbursed" else loan.get_loan_status_display()


def _rows(loans, currency, money_as_number):
    money = (lambda v: float(v or 0)) if money_as_number else (lambda v: f"{currency} {v or 0:,.2f}")
    for loan in loans:
        m = loan.applicant
        yield [
            loan.application_ref or "",
            m.full_name if m else "",
            (m.phone_number if m else "") or "",
            loan.loan_product.name if loan.loan_product else "",
            money(loan.principal_amount),
            "" if loan.interest_rate is None else f"{loan.interest_rate:g}",
            money(loan.total_repayment),
            money(loan.outstanding_balance),
            _status(loan),
            loan.sub_status.name if loan.sub_status else "",
            loan.branch.name if loan.branch else "",
            loan.assigned_officer.full_name if loan.assigned_officer else "",
            _date(loan.application_date),
            _date(loan.disbursement_date),
            _date(loan.due_date),
        ]


def build_xlsx(loans, currency="KSh"):
    # Money as real numbers so the sheet can sum and sort them.
    return table_export.build_xlsx("Loan Applications", HEADERS, _rows(loans, currency, True), XLSX_WIDTHS)


def build_pdf(loans, currency="KSh", filters_note=""):
    return table_export.build_pdf("Loan Applications", HEADERS, _rows(loans, currency, False), PDF_WIDTHS,
                                  meta=[filters_note] if filters_note else (), numeric_cols=MONEY_COLS)
