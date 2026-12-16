"""
Loan disbursement through a bank's API.

LoanDisbursementService.disburse() does the checks every payout needs
(approved, maker-checker, daily cap) and then calls queue_payout() inside its
transaction. The task sends it; the result comes back in the response (bank
transfers) or on the callback (M-Pesa via the bank), and lands in
complete_payout() / fail_payout(), which mirror the M-Pesa B2C callback.

A payout whose outcome we don't know (timeout after sending, bank 5xx) is
UNCONFIRMED: the loan stays Disbursing and staff check the bank statement,
then resolve it — it is never retried automatically, so a loan can't be paid
twice.
"""
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection as db_connection, transaction
from django.utils import timezone

from banking.bank_codes import is_known
from banking.models import BankConnection, BankPayout
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("banking.payouts")


def _new_reference():
    # Jenga wants a unique, 12-character numeric reference.
    while True:
        ref = "".join(secrets.choice("0123456789") for _ in range(12))
        if not BankPayout.objects.filter(reference=ref).exists():
            return ref


def payout_connection(connection_id):
    conn = BankConnection.objects.filter(pk=connection_id, is_active=True, payouts_enabled=True).first()
    if conn is None or conn.provider_class is None or not conn.provider_class.available:
        raise ValidationError("Choose a bank account that is set up for payouts.")
    return conn


def clean_destination(loan, conn, destination):
    """Validate where the money goes. Returns the BankPayout field values."""
    destination = destination or {}
    caps = conn.provider_class.capabilities
    channel = (destination.get("channel") or "mobile").strip()
    name = (destination.get("name") or "").strip()
    wallet = conn.provider_class.wallet_name
    if channel == BankPayout.Channel.MOBILE:
        if "payout_mobile" not in caps:
            raise ValidationError(f"{conn.display_name} can't send to mobile money.")
        if loan.payee_type == "third_party":
            raise ValidationError("This loan is paid to a third party — send it to their bank account instead.")
        phone = (destination.get("phone") or loan.applicant.phone_number or "").strip()
        digits = "".join(c for c in phone if c.isdigit())
        if len(digits) < 9:
            raise ValidationError(f"Enter the {wallet} number to send to.")
        return {"channel": channel, "destination_phone": phone[:20],
                "destination_name": (name or loan.applicant.full_name or "Borrower")[:150]}
    if channel == BankPayout.Channel.BANK:
        if "payout_bank" not in caps:
            raise ValidationError(f"{conn.display_name} can't send to bank accounts.")
        bank_code = (destination.get("bank_code") or "").strip()
        account = "".join((destination.get("account_number") or "").split())
        if not is_known(bank_code):
            raise ValidationError("Choose the receiving bank.")
        if not account:
            raise ValidationError("Enter the receiving account number.")
        if not name:
            raise ValidationError("Enter the account holder's name exactly as the bank has it.")
        return {"channel": channel, "destination_bank_code": bank_code, "destination_account": account[:40],
                "destination_name": name[:150]}
    raise ValidationError(f"Choose where to send the money: {wallet} or a bank account.")


def queue_payout(loan, conn, destination_fields, requested_by=None):
    """Inside disburse()'s transaction: record the payout and send it once that commits."""
    from loans.services.disbursement_otp import consume_authorization
    consume_authorization(loan)   # refuses unless the payout was confirmed with a code
    payout = BankPayout.objects.create(
        connection=conn, loan=loan, reference=_new_reference(), amount=loan.disbursement_amount,
        requested_by=requested_by, **destination_fields,
    )
    schema = db_connection.schema_name

    def enqueue():
        from banking.tasks import send_bank_payout_task
        send_bank_payout_task.apply_async(kwargs={"payout_id": payout.pk, "tenant_schema": schema},
                                          queue="critical")

    transaction.on_commit(enqueue)
    return payout


def callback_url(payout):
    domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
    return (f"https://{domain}/banking/hooks/{db_connection.schema_name}/"
            f"{payout.connection.callback_token}/payout/{payout.callback_secret}/")


def send(payout_id):
    """Send one queued payout. Safe to call twice: only a PENDING payout is ever sent."""
    from banking.providers.base import PayoutResult, ProviderError

    with transaction.atomic():
        payout = BankPayout.objects.select_for_update().select_related("connection", "loan").get(pk=payout_id)
        if payout.status != BankPayout.Status.PENDING:
            logger.info("[Payout] %s already %s — not sending again", payout.reference, payout.status)
            return payout
        payout.status = BankPayout.Status.PROCESSING
        payout.sent_at = timezone.now()
        payout.save(update_fields=["status", "sent_at"])

    try:
        result = payout.connection.client().send_money(payout, callback_url(payout))
    except ProviderError as e:
        if e.sent:
            return mark_unconfirmed(payout, e.code, str(e))
        result = PayoutResult(PayoutResult.FAILED, code=e.code or "ERROR", message=str(e))
    except Exception as e:
        logger.exception("[Payout] %s crashed while sending", payout.reference)
        # We can't tell whether the request left — treat as unconfirmed, never as failed.
        return mark_unconfirmed(payout, "ERROR", f"Unexpected error while sending: {e}")
    return apply_result(payout.pk, result, from_callback=False)


def apply_result(payout_id, result, *, from_callback):
    from banking.providers.base import PayoutResult

    with transaction.atomic():
        payout = BankPayout.objects.select_for_update().select_related("connection", "loan").get(pk=payout_id)
        if payout.status in (BankPayout.Status.COMPLETED, BankPayout.Status.FAILED):
            logger.info("[Payout] %s already %s — result ignored", payout.reference, payout.status)
            return payout
        payout.bank_transaction_id = (result.bank_transaction_id or payout.bank_transaction_id)[:64]
        payout.result_code = (result.code or "")[:30]
        payout.result_message = result.message or ""
        if from_callback:
            payout.raw_callback = result.raw or {}
        else:
            payout.raw_response = result.raw or {}
        payout.save(update_fields=["bank_transaction_id", "result_code", "result_message", "raw_callback",
                                   "raw_response"])
        if result.status == PayoutResult.COMPLETED:
            complete_payout(payout, when=result.completed_at)
        elif result.status == PayoutResult.FAILED:
            fail_payout(payout, result.code, result.message)
        else:
            logger.info("[Payout] %s accepted by the bank — waiting for the result", payout.reference)
    return payout


def refresh_open(conn, older_than=timedelta(minutes=2)):
    """
    Ask the provider about payouts still waiting (sent, no result yet, or
    unconfirmed after a timeout) — for providers that can be asked
    (check_payout, e.g. MTN MoMo). Returns how many were settled.
    """
    client = conn.client()
    settled = 0
    cutoff = timezone.now() - older_than
    waiting = BankPayout.objects.filter(
        connection=conn, status__in=(BankPayout.Status.PROCESSING, BankPayout.Status.UNCONFIRMED), sent_at__lte=cutoff,
    ).select_related("loan")
    for payout in waiting:
        try:
            result = client.check_payout(payout)
        except Exception as e:
            logger.warning("[Payout] Couldn't check %s: %s", payout.reference, e)
            continue
        if result is None:
            return settled          # this provider can't be asked
        if result.status != result.PROCESSING:
            apply_result(payout.pk, result, from_callback=False)
            settled += 1
    return settled


def mark_unconfirmed(payout, code, message):
    from loans.models.loan_audit_log import LoanAuditLog

    with transaction.atomic():
        payout = BankPayout.objects.select_for_update().get(pk=payout.pk)
        if payout.status in (BankPayout.Status.COMPLETED, BankPayout.Status.FAILED):
            return payout
        payout.status = BankPayout.Status.UNCONFIRMED
        payout.result_code = (code or "")[:30]
        payout.result_message = message
        payout.save(update_fields=["status", "result_code", "result_message"])
        loan = payout.loan
        loan.disbursement_error_message = (
            f"{payout.connection.display_name} didn't confirm the payment. Check the bank statement for "
            f"reference {payout.reference}, then mark it paid or failed under Integrations → Bank."
        )
        loan.save(update_fields=["disbursement_error_message"])
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Bank payout {payout.reference} unconfirmed: {message}",
            metadata={"payout_reference": payout.reference, "code": code},
        )
    logger.warning("[Payout] %s unconfirmed: %s", payout.reference, message)
    return payout


def complete_payout(payout, when=None, by=None):
    """Money left the bank: the loan goes Active, same steps as the B2C success callback. Inside an atomic block."""
    from finance.services.general_ledger_service import GeneralLedgerService
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog
    from loans.services.approval_service import LoanApprovalService
    from settings.utils import tenant_localdate

    when = when or timezone.now()
    payout.status = BankPayout.Status.COMPLETED
    payout.completed_at = when
    payout.resolved_by = by
    payout.save(update_fields=["status", "completed_at", "resolved_by"])

    loan = LoanApplication.objects.select_for_update().get(pk=payout.loan_id)
    if loan.loan_status != LoanApplication.LoanStatus.DISBURSING:
        logger.error("[Payout] %s completed but loan %s is %s — recorded on the payout only",
                     payout.reference, loan.application_ref, loan.loan_status)
        return payout
    local_day = tenant_localdate(when)
    loan.loan_status = LoanApplication.LoanStatus.ACTIVE
    loan.disbursement_date = when
    loan.due_date = loan.calculate_due_date(local_day)
    loan.disbursement_reference = (payout.bank_transaction_id or payout.reference)[:50]
    loan.disbursement_error_message = None
    loan.save(update_fields=["loan_status", "disbursement_date", "due_date", "disbursement_reference",
                             "disbursement_error_message"])
    loan.repayment_schedule.all().delete()
    LoanApprovalService.create_repayment_schedule(loan, start_date=local_day)

    GeneralLedgerService.record_disbursement(
        member=loan.applicant, loan=loan, amount=payout.amount,
        mpesa_receipt=(payout.bank_transaction_id or payout.reference)[:50],
        description=f"{payout.connection.display_name} loan disbursement to {payout.destination_label}",
        ledger_origin=payout.connection.ledger_origin, transaction_date=when,
    )
    LoanAuditLog.record(
        loan=loan, event_type=LoanAuditLog.EventType.DISBURSED,
        description=(f"Loan disbursed via {payout.connection.display_name}. Amount: {_cur()} {payout.amount} | "
                     f"To: {payout.destination_label} | Reference: {payout.reference}"
                     + (f" | Bank ref: {payout.bank_transaction_id}" if payout.bank_transaction_id else "")
                     + (" | Confirmed by staff" if by else "")),
        amount=payout.amount,
        metadata={"payout_reference": payout.reference, "bank_transaction_id": payout.bank_transaction_id},
    )
    _sms_after_commit(loan.pk, success=True)
    return payout


def fail_payout(payout, code="", message="", by=None):
    """The bank says no money moved: loan → Disbursement failed, same as a failed B2C. Inside an atomic block."""
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog

    payout.status = BankPayout.Status.FAILED
    payout.completed_at = timezone.now()
    payout.resolved_by = by
    payout.save(update_fields=["status", "completed_at", "resolved_by"])

    loan = LoanApplication.objects.select_for_update().get(pk=payout.loan_id)
    if loan.loan_status != LoanApplication.LoanStatus.DISBURSING:
        return payout
    reason = message or "The bank rejected the payment."
    loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
    loan.disbursement_error_message = reason
    loan.disbursement_failure_code = (code or "BANK_FAILED")[:50]
    loan.disbursement_failed_at = timezone.now()
    loan.save(update_fields=["loan_status", "disbursement_error_message", "disbursement_failure_code",
                             "disbursement_failed_at"])
    LoanAuditLog.record(
        loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
        description=f"Disbursement via {payout.connection.display_name} failed. Reason: {reason}",
        metadata={"payout_reference": payout.reference, "code": code},
    )
    _sms_after_commit(loan.pk, success=False, error=reason)
    return payout


def resolve(payout, *, outcome, by, bank_reference="", note=""):
    """Staff settle an unconfirmed payout after checking the bank statement."""
    with transaction.atomic():
        payout = BankPayout.objects.select_for_update().select_related("connection", "loan").get(pk=payout.pk)
        if payout.status not in (BankPayout.Status.UNCONFIRMED, BankPayout.Status.PROCESSING):
            raise ValidationError(f"This payout is already {payout.get_status_display().lower()}.")
        if note:
            payout.result_message = f"{payout.result_message}\nResolved: {note}".strip()
        if outcome == "completed":
            payout.bank_transaction_id = (bank_reference or payout.bank_transaction_id)[:64]
            payout.save(update_fields=["result_message", "bank_transaction_id"])
            return complete_payout(payout, by=by)
        if outcome == "failed":
            payout.save(update_fields=["result_message"])
            return fail_payout(payout, "STAFF_MARKED_FAILED", note or "Marked failed after checking the bank.", by=by)
    raise ValidationError("Choose whether the money was paid or not.")


def retry(loan, requested_by=None):
    """A failed bank payout sent again to the same place, as a new payout with a new reference."""
    if loan.bank_payouts.filter(status__in=BankPayout.OPEN_STATUSES).exists():
        raise ValidationError("A bank payout for this loan is still in progress.")
    last = loan.bank_payouts.order_by("-created_at").first()
    fields = {f: getattr(last, f) for f in ("channel", "destination_name", "destination_phone",
                                            "destination_bank_code", "destination_account")}
    return queue_payout(loan, payout_connection(last.connection_id), fields, requested_by=requested_by)


def _sms_after_commit(loan_id, *, success, error=None):
    schema = db_connection.schema_name

    def send_sms():
        from loans.tasks.disbursement_notification import send_disbursement_sms_task
        kwargs = {"tenant_schema": schema, "loan_id": loan_id, "success": success}
        if error:
            kwargs["error_message"] = error
        send_disbursement_sms_task.delay(**kwargs)

    transaction.on_commit(send_sms)
