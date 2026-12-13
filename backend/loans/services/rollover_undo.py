"""
Undo a rollover: the old loan is open again at what it owed, and the new loan goes.

For a rollover made by mistake or under the wrong rules (Twins Capital, Dec 2026:
loans rolled 7 days after maturity, and loans already 90+ days late rolled at
product interest plus fees again). In one transaction:

  1. the old loan's instalments the rollover closed are open again, the loan
     Active, its at-maturity action not yet run;
  2. the rollover journal is reversed (accounting tenants);
  3. every repayment on the new loan moves to the old one, through the
     reconciliation "move repayment" (reversal + re-application, same date);
  4. the rollover's automatic sub-status on the old loan is cleared;
  5. the rollover record and the new loan are deleted; an audit line on the
     old loan keeps what happened.

Refused when the new loan has been rolled over or topped up again, or the old
loan had instalments not yet due (those were retired and can't be restored).
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_rollover import LoanRollover

ZERO = Decimal("0.00")
OPEN = (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED)


def _local_day(dt):
    from settings.utils import tenant_localdate
    return tenant_localdate(dt)


def undo(rollover: LoanRollover, *, reason: str, performed_by: str, requested_by=None) -> LoanApplication:
    """Undo one rollover. Returns the reopened old loan. Raises ValidationError."""
    from finance.models import GeneralLedger
    from finance.models.reconciliation import ReconciliationAction
    from finance.services import accounting_service, reconciliation_service as recon
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    with transaction.atomic():
        rollover = LoanRollover.objects.select_for_update().get(pk=rollover.pk)
        old = LoanApplication.objects.select_for_update().get(pk=rollover.original_loan_id)
        new = LoanApplication.objects.select_for_update().get(pk=rollover.new_loan_id)
        on = _local_day(rollover.rollover_date)

        if new.loan_status not in OPEN:
            raise ValidationError(f"{new.application_ref} is {new.loan_status}; only a running loan's rollover can be undone.")
        if LoanApplication.objects.filter(rolled_over_from=new).exists():
            raise ValidationError(f"{new.application_ref} has been rolled over again; undo that first.")
        if old.repayment_schedule.filter(due_date__gt=on).exists():
            raise ValidationError(f"{old.application_ref} had instalments not yet due when it rolled over; undo by hand.")

        # 1. Reopen the old loan.
        closed_rows = old.repayment_schedule.select_for_update().filter(is_paid=True, paid_on=on)
        reopened = 0
        for row in closed_rows:
            if Decimal(row.amount_paid or 0) < Decimal(row.amount_due or 0) + Decimal(row.penalty_amount or 0):
                row.is_paid, row.paid_on = False, None
                row.save(update_fields=["is_paid", "paid_on"])
                reopened += 1
        if not reopened:
            raise ValidationError(f"Couldn't find {old.application_ref}'s instalments closed by the rollover.")
        old.loan_status = LoanApplication.LoanStatus.ACTIVE
        old.payment_complete = False
        old.maturity_actioned_on = None
        old.save(update_fields=["loan_status", "payment_complete", "maturity_actioned_on"])
        old.recalculate_outstanding_balance()
        if old.outstanding_balance != rollover.rolled_over_balance:
            raise ValidationError(
                f"{old.application_ref} reopens at {old.outstanding_balance}, not the {rollover.rolled_over_balance} "
                "it rolled over with; undo by hand.")

        # 2. The rollover journal.
        if accounting_service.is_enabled():
            accounting_service.reverse_source("rollover", new.pk, memo=f"Rollover undone: {reason}")

        # 3. Repayments on the new loan move to the old one.
        moved = ZERO
        payments = (GeneralLedger.objects.filter(loan_application=new, transaction_type__in=recon.REPAYMENT_TYPES,
                                                 entry_type=GeneralLedger.EntryType.CREDIT)
                    .exclude(suspense_item__isnull=False).order_by("transaction_date", "pk"))
        for gl in payments:
            action = ReconciliationAction(
                kind=ReconciliationAction.Kind.MOVE_REPAYMENT, amount=recon._q(gl.amount), ledger_entry=gl,
                to_loan=LoanApplication.objects.get(pk=old.pk), requested_by=requested_by,
                reason=f"Rollover {old.application_ref} → {new.application_ref} undone: {reason}",
            )
            recon._validate(action)
            action.save()
            recon._execute(action, requested_by)
            moved += recon._q(gl.amount)
        left = new.repayment_schedule.aggregate(p=Sum("amount_paid"))["p"] or ZERO
        if left > 0:
            raise ValidationError(f"{new.application_ref} still holds {left} in payments after moving them.")

        if accounting_service.is_enabled():
            from finance.models.accounting import JournalLine
            off = (JournalLine.objects.filter(loan=new).values("account_id")
                   .annotate(net=Sum(F("debit") - F("credit"))).exclude(net=0))
            if off.exists():
                raise ValidationError(f"{new.application_ref}'s journals don't net to zero after the undo: {list(off)}.")

        # 4. The rollover's automatic sub-status.
        old.refresh_from_db()
        if old.sub_status_id and old.sub_status_set_on == on and getattr(old.sub_status, "auto_apply", "") == "rollover":
            old.sub_status, old.sub_status_set_on = None, None
            old.save(update_fields=["sub_status", "sub_status_set_on"])

        # 5. The new loan goes; the old one keeps the story.
        old.recalculate_outstanding_balance()
        old.refresh_from_db()
        LoanAuditLog.record(
            loan=old, event_type=LoanAuditLog.EventType.STATUS_CHANGED, performed_by=performed_by,
            amount=rollover.rolled_over_balance,
            description=(f"Rollover to {new.application_ref} undone: {reason}. Reopened at "
                         f"{rollover.rolled_over_balance:,.2f}; {new.application_ref} (total {new.total_repayment:,.2f}) "
                         f"removed" + (f"; {moved:,.2f} paid on it moved here" if moved else "") + "."),
            metadata={"undone_rollover_to": new.application_ref, "new_total": str(new.total_repayment),
                      "moved_payments": str(moved), "rolled_on": str(on)},
        )
        LoanRepaymentSchedule.objects.filter(loan=new).delete()
        rollover.delete()
        new.delete()
        return old
