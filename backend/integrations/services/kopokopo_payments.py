"""
Kopo Kopo money, through the M-Pesa pipelines.

Kopo Kopo moves M-Pesa money, so nothing here posts to a loan or the ledger
itself — each event is turned into the same row the Daraja path uses and
handed to the same code:

  till payment        → MpesaC2BTransaction (provider=kopokopo) → the paybill
                        routing (MpesaConfirmationView._route): STK pairing,
                        loan by reference/phone/hash, else Unmatched payments
  STK push result     → MpesaSTKTransaction + a Daraja-shaped callback →
                        process_stk_repayment_task
  Send Money result   → MpesaB2CTransaction (provider=kopokopo) → the B2C
                        callback's success / failure steps

The differences live in two subclasses below (ledger origin "kopokopo_*", so
the books use the Kopo Kopo cash account; "Kopo Kopo" in descriptions).

Buy Goods tills carry no account number, so most till payments match by the
payer's phone (open_loan_for_payment's MSISDN rule). If Kopo Kopo's paybill
sends the account the customer typed, record_till_payment() picks it up and
it matches like a Daraja paybill reference.
"""
import logging
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from integrations.services.kopokopo_service import KopoKopoClient, KopoKopoError
from integrations.views.b2c_callback import MpesaB2CCallbackView
from integrations.views.c2b_callback import MpesaConfirmationView

logger = logging.getLogger("integrations.kopokopo")

KOPOKOPO = "kopokopo"
WEBHOOK_EVENTS = ("buygoods_transaction_received", "buygoods_transaction_reversed", "b2b_transaction_received")
POLL_WINDOW = timedelta(hours=48)
UNCONFIRMED_NOTE = ("Kopo Kopo didn't confirm the payment. Check the Kopo Kopo dashboard, then mark it paid or "
                    "failed under Integrations → Kopo Kopo.")

_DONE = {"transferred", "complete", "completed", "success", "successful", "processed"}
_FAILED = {"failed", "failure", "cancelled", "canceled", "reversed", "rejected", "declined", "error"}


class TillMismatch(Exception):
    """A payment for a till that isn't this lender's."""


class KopoKopoC2BRouter(MpesaConfirmationView):
    ledger_origin = "kopokopo_c2b"
    channel_label = "Kopo Kopo"


class KopoKopoB2CActions(MpesaB2CCallbackView):
    ledger_origin = "kopokopo_b2c"
    channel_label = "Kopo Kopo"

    def _map_failure_reason(self, result_code, result_desc):
        return result_desc or "Kopo Kopo couldn't send the money."


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _when(value):
    dt = parse_datetime(str(value)) if value else None
    if dt is None:
        return timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, ZoneInfo("Africa/Nairobi"))
    return dt


def _amount(value) -> Decimal:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Bad amount: {value!r}")


def _errors_text(errors) -> str:
    if not errors:
        return ""
    if isinstance(errors, (list, tuple)):
        return "; ".join(str(e) for e in errors if e)
    if isinstance(errors, dict):
        return "; ".join(f"{k}: {v}" for k, v in errors.items())
    return str(errors)


def _alert(event, detail, key):
    try:
        from lendpoint.common.security_alerts import SecurityAlertService
        SecurityAlertService.alert(event, detail, key=key)
    except Exception:
        logger.exception("[Kopo Kopo] security alert failed")


def _nine(phone):
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return digits[-9:] if len(digits) >= 9 else ""


# ─────────────────────────────────────────────────────────────────────────────
# Money in: till payments
# ─────────────────────────────────────────────────────────────────────────────

def record_till_payment(config, resource, *, topic="buygoods_transaction_received"):
    """
    One received payment (webhook or polling result) → MpesaC2BTransaction,
    then routed like a paybill payment. Safe to call twice for the same
    payment: one row per M-Pesa reference, and the routing never credits a
    receipt twice. Returns the row, or None for a payment we don't post.
    """
    from finance.models.c2b_transactions import MpesaC2BTransaction
    from finance.services.reconciliation_service import record_unmatched_c2b

    resource = resource or {}
    status = (resource.get("status") or "").lower()
    if status == "reversed":
        handle_reversal(config, resource)
        return None
    if not config.owns_till(resource.get("till_number")):
        raise TillMismatch(resource.get("till_number"))
    if (resource.get("currency") or "KES").upper() != "KES":
        logger.warning("[Kopo Kopo] %s received in %s — not posted", resource.get("reference"),
                       resource.get("currency"))
        return None
    amount = _amount(resource.get("amount"))
    if config.is_paybill:
        # `reference` is the account the customer typed (Kopo Kopo support,
        # 9 Nov 2026) — two repayments to the same loan share it — so key the
        # payment on Kopo Kopo's own transaction id.
        trans_id = str(resource.get("id") or "").strip()
        account = str(resource.get("reference") or "").strip()
    else:
        # Till: `reference` is the M-Pesa receipt (what an STK push's echo carries too).
        trans_id = str(resource.get("reference") or resource.get("id") or "").strip()
        account = (resource.get("account_number") or resource.get("bill_ref_number")
                   or resource.get("account_reference") or "")
    if not trans_id or amount <= 0:
        raise ValueError("Payment without an id/reference or amount")

    received_at = _when(resource.get("origination_time"))
    b2b = topic.startswith("b2b") or "sending_till" in resource
    c2b, created = MpesaC2BTransaction.objects.get_or_create(
        trans_id=trans_id[:64],
        defaults={
            "provider": KOPOKOPO,
            "transaction_type": ("Organization To Organization Transfer" if b2b
                                 else "Pay Bill" if config.is_paybill else "Buy Goods"),
            "trans_amount": amount,
            "trans_time": received_at,
            "raw_trans_time": timezone.localtime(received_at, ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S"),
            "business_short_code": str(resource.get("till_number") or "")[:20],
            "bill_ref_number": str(account).strip()[:50],
            "msisdn": "" if b2b else str(resource.get("sender_phone_number")
                                         or resource.get("hashed_sender_phone") or "")[:250],
            "first_name": str((resource.get("sending_till") if b2b else resource.get("sender_first_name")) or "")[:50],
            "middle_name": str(resource.get("sender_middle_name") or "")[:50],
            "last_name": str(resource.get("sender_last_name") or "")[:50],
            "status": "completed",
            "is_validated": True,
        },
    )
    logger.info("[Kopo Kopo] Till payment %s KES %s (new=%s)", trans_id, amount, created)
    if not config.collections_enabled:
        record_unmatched_c2b(c2b)       # kept for staff, not posted to a loan
        return c2b
    KopoKopoC2BRouter()._route(c2b)
    return c2b


def handle_reversal(config, resource):
    """Kopo Kopo reversed a payment. We never undo ledger entries on our own — staff reverse it."""
    from finance.models.c2b_transactions import MpesaC2BTransaction

    ref = (resource.get("id") if config.is_paybill else resource.get("reference")) or resource.get("id")
    c2b = MpesaC2BTransaction.objects.filter(trans_id=ref).first()
    logger.warning("[Kopo Kopo] Payment %s KES %s was reversed (on file: %s)", ref, resource.get("amount"),
                   bool(c2b))
    _alert("Kopo Kopo payment reversed",
           f"tenant={connection.schema_name} receipt={ref} amount={resource.get('amount')} — reverse the "
           f"repayment under Reconciliation if it was posted", f"{connection.schema_name}:k2rev:{ref}")


def request_poll(config):
    """Ask Kopo Kopo for the last 48 hours of till payments; they arrive on the poll callback."""
    now = timezone.now()
    return KopoKopoClient(config).poll(from_time=now - POLL_WINDOW, to_time=now,
                                       callback_url=config.callback_url("poll"))


def ingest_poll_result(config, payload) -> int:
    """Each transaction in a polling result goes through record_till_payment (idempotent)."""
    attrs = ((payload or {}).get("data") or {}).get("attributes") or {}
    count = 0
    for item in attrs.get("transactions") or []:
        kind = (item.get("type") or "").lower()
        topic = "b2b_transaction_received" if "till to till" in kind else "buygoods_transaction_received"
        try:
            if record_till_payment(config, item.get("resource") or {}, topic=topic) is not None:
                count += 1
        except (TillMismatch, ValueError) as e:
            logger.warning("[Kopo Kopo] Poll item skipped: %r", e)
    return count


# ─────────────────────────────────────────────────────────────────────────────
# Money in: STK push
# ─────────────────────────────────────────────────────────────────────────────

def start_stk(config, stk_tx, loan, member):
    """Send the prompt for an MpesaSTKTransaction already created by MpesaSTKService."""
    name = (getattr(member, "full_name", "") or "").split()
    try:
        payment_id = KopoKopoClient(config).stk_push(
            phone=stk_tx.phone_number, amount=stk_tx.amount,
            first_name=name[0] if name else "", last_name=" ".join(name[1:]),
            metadata={"stk_id": str(stk_tx.pk), "loan": loan.application_ref},
            callback_url=config.callback_url("stk"),
        )
    except KopoKopoError as exc:
        stk_tx.mark_failed(result_code=-1, result_description=f"STK initiation error: {exc}")
        logger.error("[Kopo Kopo] STK push for %s failed: %s", loan.application_ref, exc)
        raise
    stk_tx.mark_processing(
        merchant_request_id="", checkout_request_id=payment_id, response_code="0",
        response_description="Accepted by Kopo Kopo",
        customer_message="Check your phone and enter your M-Pesa PIN.",
    )
    logger.info("[Kopo Kopo] STK push %s sent for %s", payment_id, loan.application_ref)
    return stk_tx


def _failure_code(text):
    """Kopo Kopo only gives text for a failed prompt; map it to the M-Pesa codes stk_status words."""
    t = (text or "").lower()
    if "cancel" in t:
        return 1032
    if "insufficient" in t or "balance" in t:
        return 1
    if "pin" in t:
        return 2001
    if "timeout" in t or "timed out" in t or "expired" in t or "did not respond" in t:
        return 1037
    return -1


def stk_callback_data(attrs):
    """
    A Kopo Kopo incoming-payment result (callback or status query), in the
    shape of Daraja's Body.stkCallback — what process_stk_repayment_task
    reads. None while it's still pending.
    """
    attrs = attrs or {}
    status = (attrs.get("status") or "").lower()
    event = attrs.get("event") or {}
    resource = event.get("resource") or {}
    if status == "success" and resource.get("reference"):
        paid_at = timezone.localtime(_when(resource.get("origination_time")), ZoneInfo("Africa/Nairobi"))
        return {
            "ResultCode": 0,
            "ResultDesc": "Paid via Kopo Kopo",
            "CallbackMetadata": {"Item": [
                {"Name": "MpesaReceiptNumber", "Value": resource["reference"]},
                {"Name": "Amount", "Value": float(_amount(resource.get("amount") or 0))},
                {"Name": "PhoneNumber", "Value": "".join(c for c in str(resource.get("sender_phone_number") or "")
                                                         if c.isdigit())},
                {"Name": "TransactionDate", "Value": paid_at.strftime("%Y%m%d%H%M%S")},
            ]},
        }
    if status == "failed":
        text = _errors_text(event.get("errors")) or "Payment failed"
        return {"ResultCode": _failure_code(text), "ResultDesc": text}
    return None


def apply_stk_result(payload) -> str:
    """The STK callback. Returns what happened, for logs and tests."""
    from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
    from ussd.tasks.process_stk_repayment import process_stk_repayment_task

    data = (payload or {}).get("data") or {}
    payment_id, attrs = data.get("id"), data.get("attributes") or {}
    stk_tx = MpesaSTKTransaction.objects.filter(checkout_request_id=payment_id, provider=KOPOKOPO).first()
    if stk_tx is None:
        logger.error("[Kopo Kopo] STK result for unknown payment %s", payment_id)
        return "unknown"
    sent_id = (attrs.get("metadata") or {}).get("stk_id")
    if sent_id and sent_id != str(stk_tx.pk):
        logger.error("[Kopo Kopo] STK result %s names push %s, not %s — ignored", payment_id, sent_id, stk_tx.pk)
        return "mismatch"
    callback_data = stk_callback_data(attrs)
    if callback_data is None:
        return "pending"
    process_stk_repayment_task.delay(checkout_request_id=payment_id, callback_data=callback_data,
                                     schema_name=connection.schema_name)
    return "paid" if callback_data["ResultCode"] == 0 else "failed"


# ─────────────────────────────────────────────────────────────────────────────
# Money out: disbursements
# ─────────────────────────────────────────────────────────────────────────────

def payout_destination(loan, destination=None):
    """Where a Kopo Kopo disbursement goes → MpesaB2CTransaction field values."""
    destination = destination or {}
    if loan.payee_type == "third_party":
        channel = loan.payee_channel
        if channel not in ("paybill", "till"):
            raise ValidationError(
                f"This loan is paid to {loan.payee_name or 'a third party'} by "
                f"{loan.get_payee_channel_display() or 'another channel'}. Kopo Kopo can pay an M-Pesa paybill or "
                "till — use a bank integration or record a manual disbursement.")
        number = "".join(c for c in (loan.payee_account or "") if c.isalnum())
        if not number:
            raise ValidationError(f"Add the {channel} number to the loan's payee details first.")
        if channel == "paybill" and not (loan.payee_reference or "").strip():
            raise ValidationError("Add the paybill account number (e.g. the admission number) to the loan's "
                                  "payee details first.")
        return {"destination_type": channel, "destination_account": number[:30],
                "destination_reference": (loan.payee_reference or "").strip()[:60] if channel == "paybill" else "",
                "destination_name": (loan.payee_name or "")[:150], "phone_number": ""}
    nine = _nine(destination.get("phone") or loan.applicant.phone_number)
    if not nine:
        raise ValidationError("Enter the M-Pesa number to send to.")
    return {"destination_type": "mobile", "phone_number": f"254{nine}", "destination_account": "",
            "destination_reference": "", "destination_name": (loan.applicant.full_name or "")[:150]}


def queue_payout(loan, fields, requested_by=None):
    """Inside disburse()'s transaction: record the payout and send it once that commits."""
    from clients.models.client import Client
    from finance.models.b2c_transactions import MpesaB2CTransaction
    from loans.services.disbursement_otp import consume_authorization

    consume_authorization(loan)   # refuses unless the payout was confirmed with a code

    schema = connection.schema_name
    txn = MpesaB2CTransaction.objects.create(
        provider=KOPOKOPO, loan_application=loan, tenant=Client.objects.filter(schema_name=schema).first(),
        originator_conversation_id=f"K2-{uuid.uuid4()}",
        amount=loan.disbursement_amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP),
        status=MpesaB2CTransaction.TransactionStatus.INITIATED, **fields,
    )

    def enqueue():
        from integrations.tasks.kopokopo import kopokopo_send_money_task
        kopokopo_send_money_task.apply_async(kwargs={"txn_id": txn.pk, "tenant_schema": schema}, queue="critical")

    transaction.on_commit(enqueue)
    return txn


def _k2_destination(txn):
    loan = txn.loan_application
    common = {"amount": int(txn.amount), "description": f"Loan {loan.application_ref}"[:100],
              "nickname": (txn.destination_name or loan.application_ref)[:50], "favourite": False}
    if txn.destination_type == "paybill":
        return {"type": "paybill", "paybill_number": txn.destination_account,
                "paybill_account_number": txn.destination_reference, **common}
    if txn.destination_type == "till":
        return {"type": "till", "till_number": txn.destination_account, **common}
    return {"type": "mobile_wallet", "phone_number": txn.phone_number, "network": "Safaricom", **common}


def send_payout(txn_id):
    """Send one queued payout. Only an INITIATED payout is ever sent, so a re-run can't pay twice."""
    from finance.models.b2c_transactions import MpesaB2CTransaction
    from integrations.models.kopokopo_config import TenantKopoKopoConfig

    S = MpesaB2CTransaction.TransactionStatus
    with transaction.atomic():
        txn = MpesaB2CTransaction.objects.select_for_update().select_related("loan_application").get(pk=txn_id)
        if txn.status != S.INITIATED:
            logger.info("[Kopo Kopo] Payout %s already %s — not sending again", txn.pk, txn.status)
            return txn
        txn.status = S.PROCESSING
        txn.save(update_fields=["status", "updated_at"])

    config = TenantKopoKopoConfig.active()
    if config is None or not config.payouts_enabled:
        return _finish_failed(txn.pk, "Kopo Kopo payouts are switched off.")
    try:
        send_id = KopoKopoClient(config).send_money(
            destination=_k2_destination(txn), callback_url=config.callback_url("payout"),
            metadata={"lendpoint_id": txn.originator_conversation_id, "loan": txn.loan_application.application_ref},
        )
    except KopoKopoError as e:
        if e.sent:
            return _mark_unconfirmed(txn.pk, str(e))
        return _finish_failed(txn.pk, str(e))
    except Exception as e:
        logger.exception("[Kopo Kopo] Payout %s crashed while sending", txn.pk)
        return _mark_unconfirmed(txn.pk, f"Unexpected error while sending: {e}")
    MpesaB2CTransaction.objects.filter(pk=txn.pk).update(
        conversation_id=send_id, response_code="201", response_description="Accepted by Kopo Kopo",
        updated_at=timezone.now())
    logger.info("[Kopo Kopo] Payout %s accepted as %s", txn.pk, send_id)
    txn.refresh_from_db()
    return txn


def _mark_unconfirmed(txn_id, message):
    from finance.models.b2c_transactions import MpesaB2CTransaction
    from loans.models.loan_audit_log import LoanAuditLog

    with transaction.atomic():
        txn = MpesaB2CTransaction.objects.select_for_update().select_related("loan_application").get(pk=txn_id)
        txn.error_message = f"Unconfirmed: {message}"
        txn.save(update_fields=["error_message", "updated_at"])
        loan = txn.loan_application
        loan.disbursement_error_message = UNCONFIRMED_NOTE
        loan.save(update_fields=["disbursement_error_message"])
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=f"Kopo Kopo payout unconfirmed: {message}",
                            metadata={"lendpoint_id": txn.originator_conversation_id})
    logger.warning("[Kopo Kopo] Payout %s unconfirmed: %s", txn_id, message)
    return txn


def _finish_completed(txn_id, *, receipt, when=None, description="Paid via Kopo Kopo"):
    from finance.models.b2c_transactions import MpesaB2CTransaction

    S = MpesaB2CTransaction.TransactionStatus
    with transaction.atomic():
        txn = MpesaB2CTransaction.objects.select_for_update().select_related("loan_application").get(pk=txn_id)
        if txn.status in (S.COMPLETED, S.FAILED):
            return txn
        receipt = (receipt or f"K2-{txn.conversation_id or txn.pk}")[:50]
        txn.status = S.COMPLETED
        txn.result_code = 0
        txn.result_description = description
        txn.transaction_id = receipt
        txn.transaction_receipt = receipt
        txn.transaction_completed_at = when or timezone.now()
        txn.error_message = None
        txn.save(update_fields=["status", "result_code", "result_description", "transaction_id",
                                "transaction_receipt", "transaction_completed_at", "error_message", "updated_at"])
        KopoKopoB2CActions()._post_success_actions(txn, connection.schema_name)
    logger.info("[Kopo Kopo] Payout %s paid (%s)", txn_id, receipt)
    return txn


def _finish_failed(txn_id, reason):
    from finance.models.b2c_transactions import MpesaB2CTransaction

    S = MpesaB2CTransaction.TransactionStatus
    with transaction.atomic():
        txn = MpesaB2CTransaction.objects.select_for_update().select_related("loan_application").get(pk=txn_id)
        if txn.status in (S.COMPLETED, S.FAILED):
            return txn
        txn.status = S.FAILED
        txn.result_code = None
        txn.result_description = reason
        txn.error_message = f"Kopo Kopo: {reason}"
        txn.transaction_completed_at = timezone.now()
        txn.save(update_fields=["status", "result_code", "result_description", "error_message",
                                "transaction_completed_at", "updated_at"])
        KopoKopoB2CActions()._post_failure_actions(txn, connection.schema_name)
        loan = txn.loan_application
        loan.disbursement_failure_code = "KOPOKOPO"
        loan.save(update_fields=["disbursement_failure_code"])
    logger.warning("[Kopo Kopo] Payout %s failed: %s", txn_id, reason)
    return txn


def payout_outcome(attrs):
    """('completed', receipt, when) | ('failed', reason, None) | ('pending', '', None) from a Send Money result."""
    attrs = attrs or {}
    overall = (attrs.get("status") or "").lower()
    disbursements = [d for batch in attrs.get("transfer_batches") or [] for d in (batch.get("disbursements") or [])]
    if disbursements:
        d = disbursements[0]
        status = (d.get("status") or "").lower()
        if d.get("errors") or status in _FAILED:
            return "failed", _errors_text(d.get("errors")) or f"Kopo Kopo: {d.get('status')}", None
        if status in _DONE:
            return "completed", d.get("transaction_reference") or "", _when(d.get("origination_time"))
        return "pending", "", None
    if attrs.get("errors") or overall in _FAILED:
        return "failed", _errors_text(attrs.get("errors")) or f"Kopo Kopo: {attrs.get('status')}", None
    return "pending", "", None


def apply_payout_result(payload) -> str:
    """The Send Money callback (or a status query): settle the payout it names."""
    from finance.models.b2c_transactions import MpesaB2CTransaction

    data = (payload or {}).get("data") or {}
    attrs = data.get("attributes") or {}
    ours = (attrs.get("metadata") or {}).get("lendpoint_id")
    qs = MpesaB2CTransaction.objects.filter(provider=KOPOKOPO)
    txn = qs.filter(conversation_id=data.get("id")).first() if data.get("id") else None
    if txn is None and ours:
        txn = qs.filter(originator_conversation_id=ours).first()
    if txn is None:
        logger.error("[Kopo Kopo] Send Money result for unknown payout %s / %s", data.get("id"), ours)
        return "unknown"
    if not txn.conversation_id and data.get("id"):
        MpesaB2CTransaction.objects.filter(pk=txn.pk).update(conversation_id=data["id"])
    outcome, detail, when = payout_outcome(attrs)
    if outcome == "completed":
        _finish_completed(txn.pk, receipt=detail, when=when)
    elif outcome == "failed":
        _finish_failed(txn.pk, detail)
    return outcome


def resolve_payout(txn, *, outcome, receipt="", note=""):
    """Staff settle a payout Kopo Kopo never confirmed, after checking the Kopo Kopo dashboard."""
    from finance.models.b2c_transactions import MpesaB2CTransaction

    S = MpesaB2CTransaction.TransactionStatus
    if txn.provider != KOPOKOPO or txn.status not in (S.INITIATED, S.PROCESSING):
        raise ValidationError("This payout is already settled.")
    if outcome == "completed":
        if not receipt.strip():
            raise ValidationError("Enter the M-Pesa reference from the Kopo Kopo dashboard.")
        return _finish_completed(txn.pk, receipt=receipt.strip(),
                                 description=f"Marked paid by staff. {note}".strip())
    if outcome == "failed":
        return _finish_failed(txn.pk, note or "Marked failed by staff after checking Kopo Kopo.")
    raise ValidationError("Choose whether the money was paid or not.")


def retry_payout(loan, requested_by=None):
    """A failed Kopo Kopo disbursement sent again to the same place, as a new payout."""
    last = loan.mpesa_b2c_transactions.filter(provider=KOPOKOPO).order_by("-created_at").first()
    fields = {f: getattr(last, f) for f in ("destination_type", "destination_account", "destination_reference",
                                            "destination_name", "phone_number")}
    return queue_payout(loan, fields, requested_by=requested_by)


def sweep_payouts() -> int:
    """Ask Kopo Kopo about payouts still waiting for their callback (current schema)."""
    from finance.models.b2c_transactions import MpesaB2CTransaction
    from integrations.models.kopokopo_config import TenantKopoKopoConfig

    config = TenantKopoKopoConfig.active()
    if config is None:
        return 0
    now = timezone.now()
    waiting = MpesaB2CTransaction.objects.filter(
        provider=KOPOKOPO, status=MpesaB2CTransaction.TransactionStatus.PROCESSING,
        conversation_id__isnull=False, created_at__lte=now - timedelta(minutes=3),
        created_at__gte=now - timedelta(days=7),
    ).exclude(conversation_id="")
    client, count = KopoKopoClient(config), 0
    for txn in waiting:
        try:
            apply_payout_result(client.send_money_status(txn.conversation_id))
            count += 1
        except Exception:
            logger.exception("[Kopo Kopo] Status check for payout %s failed", txn.pk)
    return count
