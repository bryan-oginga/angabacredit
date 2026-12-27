"""
Fix how a payout was recorded by hand: its date, M-Pesa / bank code, method, or
the account it came from. Only for payouts staff recorded themselves; one sent
by M-Pesa or a bank carries the provider's own date and receipt.

The code, method and account can be fixed at any time. The date moves the whole
schedule, so it can only change while nothing has happened on the loan since.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, ProtectedError, Q
from django.utils import timezone

from finance.models.accounting import JournalEntry
from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.services.disbursement_service import PAYMENT_METHODS, _parse_date, manual_description
from settings.utils import get_tenant_timezone_name, tenant_localdate

S = LoanApplication.LoanStatus


def _date_blocker(loan, old_date):
    """Why the disbursement date can't change any more, or None."""
    if loan.topup_of_id:
        return "it is a top-up, which closed the earlier loan on that date"
    if loan.ledger_entries.exclude(transaction_type=GeneralLedger.TransactionType.DISBURSEMENT).exists():
        return "payments are already recorded on it"
    if loan.repayment_schedule.filter(amount_paid__gt=0).exists():
        return "payments are already recorded on it"
    if loan.repayment_schedule.exclude(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT,
                                       penalty_amount=0).exclude(row_type="fee", description="Fee").exists():
        return "penalties or charges have been added to it"
    if loan.due_date != loan.calculate_due_date(old_date) or loan.maturity_actioned_on or loan.restructured_on or loan.audit_logs.filter(
            event_type=LoanAuditLog.EventType.ROLLED_OVER).exists():
        return "it has been rolled over, extended or restructured"
    return None


def _ledger_entry(loan):
    entry = (GeneralLedger.objects.select_for_update()
             .filter(loan_application=loan, transaction_type=GeneralLedger.TransactionType.DISBURSEMENT)
             .order_by("id").first())
    if entry is None or entry.ledger_origin != "manual":
        raise ValidationError("Only a payout recorded by hand can be corrected.")
    return entry


def correct(loan, *, date=None, reference=None, method=None, account=None, reason="", corrected_by=""):
    """None for date / reference / (method and account) leaves it as it is. Returns the loan."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Say why it's being corrected.")
    method = (method or "").strip().lower()
    if method and method not in PAYMENT_METHODS:
        raise ValidationError("Choose mobile money, bank or cash.")

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in (S.ACTIVE, S.DISBURSED):
            raise ValidationError("Only a running loan's disbursement can be corrected.")
        entry = _ledger_entry(loan)
        tz = ZoneInfo(get_tenant_timezone_name())
        old_date = entry.transaction_date.astimezone(tz).date()
        notes = []

        if date:
            try:
                day = _parse_date(date)
            except ValueError:
                raise ValidationError("Use YYYY-MM-DD for the date.")
            if day != old_date:
                if day > tenant_localdate():
                    raise ValidationError("The disbursement date can't be in the future.")
                why = _date_blocker(loan, old_date)
                if why:
                    raise ValidationError(f"The date can't be changed: {why}.")
                _move(loan, entry, day, tz)
                notes.append(f"date {old_date:%d/%m/%Y} → {day:%d/%m/%Y}, now due {loan.due_date:%d/%m/%Y}")

        if reference is not None:
            code = reference.strip()[:50]
            before = entry.payment_reference
            if code and code != before:
                clash = (GeneralLedger.objects.exclude(pk=entry.pk)
                         .filter(reference__iexact=code).exclude(loan_application=loan).first())
                if clash is not None:
                    raise ValidationError(f"{code} is already recorded on another payment.")
                entry.reference = loan.disbursement_reference = code
                loan.save(update_fields=["disbursement_reference"])
                notes.append(f"reference {before or 'none'} → {code}")

        if method or account is not None:
            description = manual_description(loan, method, (account or "").strip()[:60])
            if description != entry.description:
                entry.description = description
                notes.append(f"paid via {method.upper() or 'an unnamed method'}"
                             + (f" from {account.strip()}" if account and account.strip() else ""))

        if not notes:
            raise ValidationError("Nothing to change.")
        entry.save(update_fields=["transaction_date", "reference", "description"])
        _repost(entry, old_date)
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED, performed_by=corrected_by,
            description=f"Disbursement record corrected: {'; '.join(notes)}. Reason: {reason}",
            metadata={"disbursement_correction": notes, "reason": reason})
    return loan


def _move(loan, entry, day, tz):
    from loans.services.approval_service import LoanApprovalService
    when = datetime(day.year, day.month, day.day, tzinfo=tz)
    entry.transaction_date = loan.disbursement_date = when
    loan.due_date = loan.calculate_due_date(day)
    loan.is_overdue = False
    loan.save(update_fields=["disbursement_date", "due_date", "is_overdue"])
    loan.repayment_schedule.all().delete()
    LoanApprovalService.create_repayment_schedule(loan, start_date=day)
    loan.recalculate_outstanding_balance()


def _repost(entry, old_date):
    """The books follow: reverse the old posting on its own date and post the corrected one."""
    from finance.services import accounting_service as books
    if not books.is_enabled():
        return
    old = JournalEntry.objects.filter(source_type="disbursement", source_id=str(entry.pk),
                                      is_reversed=False, reversal_of__isnull=True).first()
    if old is None:
        return
    books.reverse(old, date=old_date, memo=f"Corrected: {old.memo}")
    entry.refresh_from_db()
    books.hook_disbursement(entry)


def undo(loan, *, reason="", undone_by=""):
    """
    Take back a payout recorded by mistake (wrong client, wrong loan, never paid):
    the loan goes back to Approved, as if it had never been paid out, ready to be
    disbursed properly or rejected. Only while nothing has happened on it since
    (same rule as moving the date) and only for a payout recorded by hand.

    The disbursement ledger row is removed, so every disbursement report stops
    counting it; the double-entry posting is reversed on its own date. The loan's
    audit log keeps the full record: amount, date, reference and reason.
    """
    from commissions.models import Commission
    from finance.services import accounting_service as books
    from members.models import Member
    from members.services import registration_fee

    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Say why the disbursement is being undone.")

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in (S.ACTIVE, S.DISBURSED):
            raise ValidationError("Only a running loan's disbursement can be undone.")
        entry = _ledger_entry(loan)
        tz = ZoneInfo(get_tenant_timezone_name())
        old_date = entry.transaction_date.astimezone(tz).date()
        why = _date_blocker(loan, old_date)
        if why:
            raise ValidationError(f"The disbursement can't be undone: {why}.")
        if GeneralLedger.objects.filter(loan_application=loan,
                                        transaction_type=GeneralLedger.TransactionType.DISBURSEMENT).count() > 1:
            raise ValidationError("The disbursement can't be undone: it was paid out in more than one part.")

        earned = list(Commission.objects.select_for_update().filter(loan=loan)
                      .exclude(status=Commission.Status.REVERSED))
        if any(c.paid_amount > 0 for c in earned):
            raise ValidationError("A commission earned on this loan has been paid. Void that payment first "
                                  "(Commissions), then undo the disbursement.")

        amount, reference, entry_id = entry.amount, entry.payment_reference, entry.pk

        # Books: cancel the payout posting, and a processing fee booked as income at payout, on their own dates.
        if books.is_enabled():
            postings = JournalEntry.objects.filter(is_reversed=False, reversal_of__isnull=True).filter(
                Q(source_type="disbursement", source_id=str(entry.pk))
                | Q(source_type="upfront_fee", source_id__startswith=f"fee-{loan.pk}-"))
            for je in postings:
                books.reverse(je, date=je.date, memo=f"Disbursement undone: {je.memo}")
        loan.upfront_fee_payments.filter(settled_at__isnull=False).update(settled_at=None)

        # A registration fee taken out of this payout isn't paid after all.
        fee = registration_fee._entry(loan)
        if fee and fee.get("deduct"):
            Member.objects.filter(pk=loan.applicant_id, registration_fee_loan=loan).update(registration_fee_paid=False)

        for c in earned:
            c.status = Commission.Status.REVERSED
            c.reversed_at = timezone.now()
            c.save(update_fields=["status", "reversed_at"])

        # Ledger: drop the row and close the gap in the client's running balance.
        member = Member.objects.select_for_update().get(pk=loan.applicant_id)
        (GeneralLedger.objects.filter(member=member, id__gt=entry.pk)
         .exclude(transaction_type__in=[GeneralLedger.TransactionType.WALLET_CREDIT,
                                        GeneralLedger.TransactionType.WALLET_DEBIT])
         .update(balance_before=F("balance_before") + amount, balance_after=F("balance_after") + amount))
        member.account_balance = (member.account_balance or 0) + amount
        member.save(update_fields=["account_balance"])
        try:
            entry.delete()
        except ProtectedError:
            raise ValidationError("The disbursement can't be undone: other records point to this payment.")

        loan.repayment_schedule.all().delete()
        loan.loan_status = S.APPROVED
        loan.disbursement_date = None
        loan.disbursement_reference = None
        loan.due_date = None
        loan.is_overdue = False
        loan.save(update_fields=["loan_status", "disbursement_date", "disbursement_reference", "due_date", "is_overdue"])

        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED, performed_by=undone_by, amount=amount,
            description=(f"Disbursement undone — loan back to Approved. Was paid out {old_date:%d/%m/%Y}, "
                         f"amount {amount}{', reference ' + reference if reference else ''}. Reason: {reason}"),
            metadata={"disbursement_undone": {"date": str(old_date), "amount": str(amount),
                                              "reference": reference, "ledger_entry": entry_id}, "reason": reason})
    return loan

