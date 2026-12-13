"""
Writing off an unrecoverable loan.

The loan leaves the open portfolio (arrears, PAR, collection sheets, penalties
and reminders all look only at Active/Disbursed loans). Its schedule is left
as it was, so money that still comes in can be recorded against it as a
recovery; if a recovery clears the whole balance the loan closes as usual.

Books (when enabled): the principal still on loans receivable moves to
5900 Bad Debts Written Off. Unpaid interest/fees were never booked (cash
basis), so there is nothing else to reverse.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from settings.utils import tenant_localdate

WRITABLE_OFF = (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED)


def write_off(loan: LoanApplication, *, reason: str, performed_by: str = None, on=None,
              sub_status=None) -> LoanApplication:
    """sub_status: optional Defaulted sub-status (loans.LoanSubStatus or id) set in the same step —
    "Mark as Defaulted → Legal"."""
    from loans.services import sub_status as subs

    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A reason is required to write off a loan.")
    sub = subs.resolve(sub_status)
    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in WRITABLE_OFF:
            raise ValidationError(f"Only active loans can be written off (this one is {loan.get_loan_status_display()}).")
        subs.check_fits(loan, sub, status=LoanApplication.LoanStatus.WRITTEN_OFF)
        loan.recalculate_outstanding_balance()
        loan.loan_status = LoanApplication.LoanStatus.WRITTEN_OFF
        loan.written_off_on = on or tenant_localdate()
        loan.written_off_amount = loan.outstanding_balance
        loan.is_overdue = False
        loan.save(update_fields=["loan_status", "written_off_on", "written_off_amount", "is_overdue"])

        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Loan written off. Balance written off: {loan.written_off_amount}. Reason: {reason}",
            amount=loan.written_off_amount, performed_by=performed_by,
            metadata={"write_off": True, "reason": reason},
        )

        if sub is not None:
            subs.set_sub_status(loan, sub, performed_by=performed_by, on=loan.written_off_on, locked=True)

        from finance.services import accounting_service
        accounting_service.hook_write_off(loan)

        from loans.services.first_term_alert import alert as first_term_alert
        written = loan
        transaction.on_commit(lambda: first_term_alert(written, "written_off"))
    return loan
