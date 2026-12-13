"""
The loan agreement for one loan: the parties, the terms, the schedule, the
collateral and guarantors, and the product's own clauses with {placeholders}
filled in. The frontend lays it out for printing and signing.

Clauses come from LoanProduct.agreement_terms; a product without its own uses
DEFAULT_TERMS. Unknown {placeholders} are left as typed, so a typo shows up
on the printout instead of disappearing.
"""
import re
from decimal import Decimal

PLACEHOLDERS = {
    "lender_name": "Your organisation's name",
    "borrower_name": "Borrower's full name",
    "borrower_id_number": "Borrower's ID number",
    "borrower_phone": "Borrower's phone",
    "loan_ref": "Loan number",
    "product": "Loan product",
    "principal": "Amount borrowed",
    "interest_rate": "Interest rate, e.g. 25% per month",
    "term": "Loan term",
    "total_repayment": "Total to repay",
    "first_due_date": "First installment date",
    "last_due_date": "Final due date",
    "installments": "Number of installments",
    "collateral": "Collateral, e.g. Toyota Probox reg. KDA 123T",
    "date": "Date of the agreement",
}

DEFAULT_TERMS = """\
1. {lender_name} ("the Lender") agrees to lend {borrower_name} ("the Borrower"), ID number {borrower_id_number}, the sum of {principal} under loan number {loan_ref}.
2. Interest is charged at {interest_rate}. The Borrower agrees to repay a total of {total_repayment} in {installments} installment(s), as set out in the repayment schedule, the last falling due on {last_due_date}.
3. Payments are made through the Lender's M-Pesa paybill or as the Lender directs, quoting the loan number. Payments are applied to penalties first, then fees, then interest, then principal.
4. If an installment is not paid by its due date, penalties apply as set out in the Lender's loan product terms, and the Lender may contact the Borrower and any guarantor to recover the amount due.
5. The loan is secured by: {collateral}. The Borrower confirms they own it, that it is not pledged elsewhere, and will not sell, transfer or encumber it until the loan is repaid in full. The original documents remain with the Lender until then.
6. If the Borrower defaults, the Lender may, after giving notice as required by law, recover the outstanding amount by realising the security, together with the costs of doing so.
7. The Borrower may repay the loan early. Any reduction in interest follows the Lender's early settlement terms.
8. The Borrower confirms the information given in the application is true and agrees to the Lender sharing repayment information with licensed credit reference bureaus.
"""


def _money(sym, v):
    return f"{sym} {Decimal(v or 0):,.2f}"


def _fill(text, values):
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


def _fmt_date(d):
    if d is None:
        return "—"
    if hasattr(d, "date") and callable(d.date):
        d = d.date()
    return d.strftime("%d %B %Y")


def currency_symbol():
    try:
        from settings.models.localization_settings import LocalizationSettings
        loc = LocalizationSettings.objects.first()
        return loc.get_currency_symbol_display_value() if loc else "KES"
    except Exception:
        return "KES"


def organisation(request=None):
    from settings.models.organization_profile import OrganizationProfile
    p = OrganizationProfile.objects.filter(pk=1).first()
    if p is None:
        return {"name": "", "legal_name": "", "logo_url": None, "address": "", "phone": "", "email": "",
                "registration_number": ""}
    logo = None
    if p.logo:
        url = p.logo.url
        logo = url if url.startswith("http") or request is None else request.build_absolute_uri(url)
    return {
        "name": p.trading_name or p.organization_name, "legal_name": p.organization_name, "logo_url": logo,
        "address": ", ".join(x for x in (p.physical_address, p.postal_address, p.city) if x),
        "phone": p.primary_phone, "email": p.primary_email,
        "registration_number": p.registration_number or "",
    }


def _schedule(loan):
    """Saved rows once the loan has a schedule; before that, the schedule it will get."""
    rows = list(loan.repayment_schedule.exclude(row_type="penalty").order_by("due_date", "installment_number"))
    if rows:
        return [{"number": r.installment_number, "due_date": r.due_date,
                 "principal": r.principal_due, "interest": r.interest_due, "fee": r.fee_due,
                 "amount": r.amount_due, "description": r.description} for r in rows]
    from loans.services.loan_terms import loan_schedule
    from settings.utils import tenant_localdate
    start = loan.disbursement_date.date() if loan.disbursement_date else tenant_localdate()
    try:
        preview = loan_schedule(loan, start, total=loan.total_repayment or None)
    except Exception:
        return []
    return [{"number": r.number, "due_date": r.due_date, "principal": r.principal, "interest": r.interest,
             "fee": r.fee, "amount": r.amount, "description": ""} for r in preview]


def _collateral_line(c):
    bits = (c.name, c.registration_number and f"reg. {c.registration_number}",
            c.logbook_number and f"logbook no. {c.logbook_number}", c.serial_number and f"no. {c.serial_number}")
    return " ".join(x for x in bits if x)


def build(loan, request=None):
    from members.services import address_levels
    from settings.utils import tenant_localdate

    member = loan.applicant
    tu = member.tenant_user
    product = loan.loan_product
    sym = currency_symbol()
    org = organisation(request)
    schedule = _schedule(loan)
    collateral = list(loan.collateral.all())
    guarantors = list(loan.guarantors.all())

    period = product.get_interest_rate_period_display() if product.interest_rate_period else ""
    rate = f"{Decimal(loan.interest_rate or 0).normalize():f}%" + (f" {period.lower()}" if period else "")
    due_dates = [r["due_date"] for r in schedule]
    total = loan.total_repayment or sum((r["amount"] or 0 for r in schedule), Decimal(0))

    values = {
        "lender_name": org["name"] or "the Lender",
        "borrower_name": tu.full_name, "borrower_id_number": member.id_number or "—",
        "borrower_phone": tu.phone_number or "—", "loan_ref": loan.application_ref,
        "product": product.name or "", "principal": _money(sym, loan.principal_amount),
        "interest_rate": rate, "term": loan.term_label, "total_repayment": _money(sym, total),
        "first_due_date": _fmt_date(min(due_dates) if due_dates else None),
        "last_due_date": _fmt_date(max(due_dates) if due_dates else loan.due_date),
        "installments": len(schedule) or 1,
        "collateral": "; ".join(_collateral_line(c) for c in collateral) or "no collateral",
        "date": _fmt_date(tenant_localdate()),
    }
    terms = (product.agreement_terms or "").strip() or DEFAULT_TERMS

    return {
        "organisation": org,
        "currency": sym,
        "date": tenant_localdate(),
        "loan": {
            "id": loan.pk, "ref": loan.application_ref, "product": product.name, "status": loan.loan_status,
            "principal": loan.principal_amount, "interest_rate": rate, "term": loan.term_label,
            "processing_fee": loan.processing_fee, "total_repayment": total,
            "disbursement_amount": loan.disbursement_amount, "application_date": loan.application_date,
            "disbursement_date": loan.disbursement_date, "due_date": loan.due_date,
            "payee": loan.payee_label() if loan.payee_type else "",
        },
        "borrower": {
            "name": tu.full_name, "id_number": member.id_number or "", "phone": tu.phone_number or "",
            "email": tu.email or "", "kra_pin": member.kra_pin_number,
            "address": address_levels.text(member),
            "business_name": member.business_name, "membership_number": member.membership_number,
        },
        "schedule": schedule,
        "collateral": [{
            "type": c.get_type_display(), "name": c.name, "valuation": c.valuation,
            "details": " · ".join(x for x in (
                c.registration_number and f"Reg {c.registration_number}",
                c.logbook_number and f"Logbook {c.logbook_number}",
                c.chassis_number and f"Chassis {c.chassis_number}",
                c.engine_number and f"Engine {c.engine_number}",
                c.make_model, c.colour, c.year_of_manufacture and str(c.year_of_manufacture),
                c.serial_number and f"No. {c.serial_number}", c.location) if x),
        } for c in collateral],
        "guarantors": [{"name": g.full_name or "", "phone": g.phone_number or "", "id_number": g.national_id or ""}
                       for g in guarantors],
        "terms": _fill(terms, values) + _guarantor_recovery_clause(terms, guarantors),
    }


def _guarantor_recovery_clause(terms, guarantors):
    """
    While guarantor recovery is on (loans.services.guarantor_recovery), a loan
    with guarantors states it in its terms, so the borrower and each guarantor
    sign with knowledge of it.
    """
    from finance.services.member_accounts import label
    from loans.services.guarantor_recovery import settings_on

    fs = settings_on()
    if fs is None or not guarantors:
        return ""
    numbered = re.findall(r"^\s*(\d+)\.", terms, flags=re.M)
    lead = f"{int(numbered[-1]) + 1}. " if numbered else ""
    days = fs.guarantor_recovery_after_days
    account = label(fs.guarantor_recovery_account_type)
    return ("" if terms.endswith("\n") else "\n") + (
        f"{lead}Each guarantor agrees that if an installment is still unpaid {days} day{'s' if days != 1 else ''} "
        f"after its due date, the Lender may pay it from the money the guarantor holds with the Lender "
        f"({account}), up to the amount guaranteed, without further notice. The Lender will tell the guarantor "
        f"and the Borrower by SMS or email each time it does so.\n"
    )
