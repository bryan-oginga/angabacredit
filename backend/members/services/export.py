"""Excel / PDF exports of the client list (whatever filters and search are applied)."""
from django.utils import timezone

from lendpoint.common import table_export

HEADERS = ["Client", "Membership #", "Phone", "Email", "ID number", "Branch", "KYC", "Status",
           "Fee", "Loan limit", "Credit score", "Account manager", "Joined"]
XLSX_WIDTHS = [28, 14, 16, 28, 13, 18, 10, 10, 8, 16, 11, 22, 13]
PDF_WIDTHS = [34, 18, 22, 34, 16, 20, 13, 13, 11, 22, 12, 26, 17]


def _rows(members, currency):
    for m in members:
        tu = m.tenant_user
        yield [
            m.full_name,
            m.membership_number or "",
            (tu.phone_number if tu else "") or "",
            (tu.email if tu else "") or "",
            m.id_number or "",
            (tu.branch.name if tu and tu.branch else "") or "",
            "Verified" if m.is_kyc_verified else "Pending",
            "Active" if m.is_activated else "Inactive",
            "Paid" if m.registration_fee_paid else "Unpaid",
            f"{currency} {m.loan_limit or 0:,.2f}",
            "" if m.credit_score is None else str(m.credit_score),
            m.account_manager.full_name if m.account_manager else "",
            timezone.localtime(m.created_at).strftime("%d %b %Y") if m.created_at else "",
        ]


def build_xlsx(members, currency="KSh"):
    return table_export.build_xlsx("Clients", HEADERS, _rows(members, currency), XLSX_WIDTHS)


def build_pdf(members, currency="KSh", filters_note=""):
    return table_export.build_pdf("Clients", HEADERS, _rows(members, currency), PDF_WIDTHS,
                                  meta=[filters_note] if filters_note else (), numeric_cols=(9,))
