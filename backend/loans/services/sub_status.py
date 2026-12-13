"""
Loan sub-statuses (loans.LoanSubStatus): set one on a loan, apply one
automatically (rollover, collateral sale), and count loans per sub-status.

A sub-status is a label under the loan's status. Nothing here changes the
status itself: "Mark as Defaulted" is the write-off (write_off_service) with a
sub-status set in the same step.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Sum

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_sub_status import LoanSubStatus
from settings.utils import tenant_localdate


def resolve(value):
    """A LoanSubStatus from an instance, id or None/"" (= no sub-status)."""
    if value in (None, "", 0, "0", "none"):
        return None
    if isinstance(value, LoanSubStatus):
        return value
    try:
        return LoanSubStatus.objects.get(pk=int(value))
    except (LoanSubStatus.DoesNotExist, TypeError, ValueError):
        raise ValidationError("That sub-status doesn't exist.")


def check_fits(loan, sub_status, *, status=None):
    """Raise unless sub_status may be set on loan (in `status`, default its current one)."""
    if sub_status is None:
        return
    group = LoanSubStatus.group_for(status or loan.loan_status)
    if group is None:
        raise ValidationError(f"A {loan.get_loan_status_display().lower()} loan can't have a sub-status.")
    if sub_status.group != group:
        raise ValidationError(f"'{sub_status.name}' is a sub-status of {sub_status.get_group_display()} loans, "
                              f"and this loan is {LoanSubStatus.Group(group).label.lower()}.")
    if not sub_status.is_active:
        raise ValidationError(f"'{sub_status.name}' is switched off.")


def set_sub_status(loan, sub_status, *, performed_by=None, note="", on=None, locked=False):
    """Set (or clear, with None) the loan's sub-status, and log the change. Returns the loan."""
    sub_status = resolve(sub_status)
    with transaction.atomic():
        if not locked:
            loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        check_fits(loan, sub_status)
        before = loan.effective_sub_status
        if (before.pk if before else None) == (sub_status.pk if sub_status else None):
            return loan
        loan.sub_status = sub_status
        loan.sub_status_set_on = (on or tenant_localdate()) if sub_status else None
        loan.save(update_fields=["sub_status", "sub_status_set_on"])
        what = (f"Sub-status changed from '{before.name}' to '{sub_status.name}'" if before and sub_status
                else f"Sub-status set to '{sub_status.name}'" if sub_status
                else f"Sub-status '{before.name}' removed")
        note = (note or "").strip()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=what + (f". Note: {note}" if note else "."), performed_by=performed_by,
            metadata={"sub_status": sub_status.pk if sub_status else None,
                      "sub_status_before": before.pk if before else None, "note": note},
        )
    return loan


def auto_apply(loan, trigger, *, performed_by=None, on=None):
    """Set the lender's sub-status for `trigger` ("rollover", "collateral_sale") if they have one for the
    loan's current status. No sub-status defined → nothing happens."""
    loan.refresh_from_db(fields=["loan_status", "sub_status", "sub_status_set_on"])
    group = LoanSubStatus.group_for(loan.loan_status)
    if group is None:
        return loan
    sub = LoanSubStatus.objects.filter(auto_apply=trigger, group=group, is_active=True).first()
    if sub is None:
        return loan
    return set_sub_status(loan, sub, performed_by=performed_by, on=on,
                          note="Set automatically" + (" (rolled over)" if trigger == "rollover"
                                                      else " (collateral sold)"))


def usage():
    """{sub_status_id: {"loans": n, "balance": Decimal}} for loans whose sub-status counts."""
    rows = (LoanApplication.objects.filter(LoanSubStatus.matching_q())
            .values("sub_status").annotate(n=Count("id"), balance=Sum("outstanding_balance")))
    return {r["sub_status"]: {"loans": r["n"], "balance": r["balance"] or Decimal("0.00")} for r in rows}


def filter_loans(qs, value):
    """Narrow a loan queryset to a sub-status id, or "none" for loans without one that counts."""
    if value in (None, ""):
        return qs
    if str(value) == "none":
        return qs.exclude(LoanSubStatus.matching_q())
    return qs.filter(LoanSubStatus.matching_q()).filter(sub_status_id=value)
