"""
Move a migrated loan to another product.

Only for opening-balance loans brought in from another system (imported_from set, frozen: no new
interest, penalties or at-maturity action). On those, the product is a label: the balance is the
signed-off opening balance and nothing recalculates it, so moving it changes no money. Normal loans
keep their product for life, because the product sets their interest, fees and schedule.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct


def can_change_product(loan) -> bool:
    return bool(loan.imported_from) and loan.penalty_waived and loan.maturity_action == "none"


def change_product(loan, product, *, performed_by=None, note=""):
    if not isinstance(product, LoanProduct):
        product = LoanProduct.objects.filter(pk=product).first()
        if product is None:
            raise ValidationError("That loan product doesn't exist.")
    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().select_related("loan_product").get(pk=loan.pk)
        if not can_change_product(loan):
            raise ValidationError("Only migrated opening-balance loans can be moved to another product.")
        before = loan.loan_product
        if before.pk == product.pk:
            return loan
        balance = loan.outstanding_balance
        loan.loan_product = product
        loan.save(update_fields=["loan_product"])
        note = (note or "").strip()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Product changed from '{before.name}' to '{product.name}'. Balance unchanged "
                        f"({balance:,.2f})." + (f" Note: {note}" if note else ""),
            performed_by=performed_by,
            metadata={"product_changed": True, "from": before.pk, "to": product.pk, "note": note},
        )
    return loan
