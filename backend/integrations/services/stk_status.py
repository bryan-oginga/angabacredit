"""
integrations/services/stk_status.py

Status handling for the mobile app's member-initiated STK repayments
(portal.api.views.loan_repayment). The app can't receive the M-Pesa
callback, so it polls a status endpoint after "check your phone"; this
module answers that poll.

Two jobs:

1. reconcile_pending(): the STK callback is fire-once and sometimes late
   or lost, which would leave a member watching "Confirming…" long after
   they cancelled the prompt. Once a push has been PROCESSING past a short
   grace period, ask M-Pesa (STK Push Query) and settle FAILURES only.
   A query success is never credited here — it carries no receipt number,
   and crediting stays with the callback → process_stk_repayment_task
   path, which is idempotent on the receipt.

2. status_payload(): turn M-Pesa's terse ResultCode/ResultDesc into a
   reason code + a message a member understands ("You cancelled the
   payment" rather than "Request cancelled by user").

3. Callback never arrives (Safaricom's sandbox often doesn't send one, and
   a live callback can be lost): once the STK query has confirmed the
   payment (ResultCode 0) and CALLBACK_GRACE_SECONDS have passed with no
   callback, credit it through the SAME task the callback uses, with a
   provisional receipt "QRY-<CheckoutRequestID>" (the query carries no
   M-Pesa receipt). A late real callback is then a duplicate: the task skips
   re-crediting and swaps the real receipt in. sweep_pending() runs this from
   Celery beat so a payment is credited even if the member closed the app.
"""
from __future__ import annotations

import logging

from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone

logger = logging.getLogger("integrations.stk_status")

# Don't ask M-Pesa before the member has had a real chance to see the
# prompt and enter their PIN — queried too early, it only says "processing".
QUERY_GRACE_SECONDS = 8
# Polls arrive every ~3s per open screen; one query per push per window
# keeps us well clear of Safaricom's rate limits.
QUERY_MIN_INTERVAL_SECONDS = 10
# After Safaricom answers with a rate-limit fault (HTTP 429).
RATE_LIMIT_BACKOFF_SECONDS = 30
# How long a query-confirmed payment waits for the real callback (which
# carries the M-Pesa receipt) before we credit it ourselves.
CALLBACK_GRACE_SECONDS = 45
PROVISIONAL_RECEIPT_PREFIX = "QRY-"
# An unanswered prompt expires on the phone after about a minute. Past this,
# a push still PROCESSING gets a final answer for the app ("no reply") instead
# of "pending" forever. The row itself stays PROCESSING: a late callback can
# still credit it, and we never tell a member "no money was taken" unless
# M-Pesa said so.
PROMPT_EXPIRY_SECONDS = 90
# Stop asking M-Pesa about a push after this; only the callback can settle it.
QUERY_GIVE_UP_SECONDS = 15 * 60

# reason, title, message — keyed by M-Pesa STK ResultCode.
# Short, plain wording — "payment prompt", never "M-Pesa prompt".
_TIMED_OUT = ("timeout", "Payment prompt timed out", "No money was taken. Please try again.")
_NOT_SENT = ("send_failed", "Payment prompt not sent", "We couldn't reach your phone. Please try again.")
_RESULTS = {
    1:    ("insufficient_funds", "Not enough balance", "Top up your M-Pesa and try again."),
    1001: ("busy", "Phone is busy", "Another payment is in progress. Wait a minute, then try again."),
    1019: _TIMED_OUT,
    1025: _NOT_SENT,
    1032: ("cancelled", "Payment cancelled", "No money was taken."),
    1037: _TIMED_OUT,
    2001: ("wrong_pin", "Wrong PIN", "No money was taken. Please try again."),
    9999: _NOT_SENT,
}
_EXPIRED = _TIMED_OUT
_GENERIC_FAIL = ("failed", "Payment failed", "The payment did not go through. No money was taken.")

_NO_REPLY = ("no_reply", "No reply from M-Pesa",
             "Paid? It will show in Activity soon.")
_CONFIRMED = ("confirmed", "Payment received",
              "Your payment has been confirmed. It will show on your loan in a moment.")


def _paid_key(stk_tx) -> str:
    return f"stk:paid:{connection.schema_name}:{type(stk_tx).__name__}:{stk_tx.pk}"


# MpesaSTKTransaction has more states than the app needs; collapse them.
_APP_STATUS = {
    "INITIATED": "processing",
    "PROCESSING": "processing",
    "COMPLETED": "completed",
    "FAILED": "failed",
    "TIMEOUT": "failed",
    "CANCELLED": "failed",
}


def describe_failure(result_code, result_description: str = "") -> tuple[str, str, str]:
    """(reason, title, message) for a failed STK result."""
    try:
        code = int(result_code) if result_code is not None else None
    except (TypeError, ValueError):
        code = None
    if code in _RESULTS:
        return _RESULTS[code]
    desc = (result_description or "").lower()
    if "cancel" in desc:
        return _RESULTS[1032]
    if "insufficient" in desc or "balance" in desc:
        return _RESULTS[1]
    if "expired" in desc or "timeout" in desc or "timed out" in desc:
        return _EXPIRED
    if "pin" in desc or "initiator information is invalid" in desc:
        return _RESULTS[2001]
    return _GENERIC_FAIL


def status_payload(stk_tx) -> dict:
    """Response body for the status endpoint: status + reason/title/message."""
    status = _APP_STATUS.get(stk_tx.status, "processing")
    payload = {"id": str(stk_tx.pk), "status": status, "amount": str(stk_tx.amount)}

    if status == "failed":
        if stk_tx.status == "TIMEOUT":
            reason, title, message = _EXPIRED
        elif stk_tx.status == "CANCELLED":
            reason, title, message = _RESULTS[1032]
        else:
            reason, title, message = describe_failure(stk_tx.result_code, stk_tx.result_description)
    elif status == "completed":
        reason, title, message = "completed", "Payment successful", "Your payment was received."
    elif cache.get(_paid_key(stk_tx)):
        # STK query said paid; the callback (which credits it) is on its way.
        status = "completed"
        reason, title, message = _CONFIRMED
    elif timezone.now() - stk_tx.created_at > timezone.timedelta(seconds=PROMPT_EXPIRY_SECONDS):
        status = "unknown"
        reason, title, message = _NO_REPLY
    else:
        reason, title, message = "pending", "Check your phone", "Enter your M-Pesa PIN on the prompt."

    payload.update({"status": status, "reason": reason, "title": title, "message": message})
    return payload


def reconcile_pending(stk_tx, *, log_label: str):
    """
    Ask M-Pesa for the verdict on a push that's been PROCESSING past the
    grace period, and mark it FAILED if M-Pesa says it failed or expired.
    Never marks anything COMPLETED. Any inconclusive answer or error
    leaves it PROCESSING — a merely-late callback still wins normally.
    """
    model = type(stk_tx)
    age = timezone.now() - stk_tx.created_at
    if stk_tx.status != model.TransactionStatus.PROCESSING or not stk_tx.checkout_request_id:
        return stk_tx
    if cache.get(_paid_key(stk_tx)) and getattr(stk_tx, "provider", "daraja") != "kopokopo":
        # (Kopo Kopo pushes are credited with their real receipt in _reconcile_kopokopo.)
        # Already confirmed paid by a query — no need to ask again; credit
        # it once the callback has had its chance.
        if age >= timezone.timedelta(seconds=CALLBACK_GRACE_SECONDS):
            _credit_from_query(stk_tx, log_label)
        return stk_tx
    if (
        age < timezone.timedelta(seconds=QUERY_GRACE_SECONDS)
        or age > timezone.timedelta(seconds=QUERY_GIVE_UP_SECONDS)
    ):
        return stk_tx

    throttle_key = f"stk:queried:{connection.schema_name}:{model.__name__}:{stk_tx.pk}"
    if not cache.add(throttle_key, 1, timeout=QUERY_MIN_INTERVAL_SECONDS):
        return stk_tx

    if getattr(stk_tx, "provider", "daraja") == "kopokopo":
        return _reconcile_kopokopo(stk_tx, log_label)

    from integrations.models.mpesa_config import TenantMpesaConfig
    from integrations.services.mpesa_service import MpesaClient

    config = TenantMpesaConfig.primary()
    if config is None:
        return stk_tx

    try:
        result = MpesaClient(config).query_stk_status(stk_tx.checkout_request_id)
    except Exception as exc:
        logger.warning("[%s] STK query failed for tx=%s: %s", log_label, stk_tx.pk, exc)
        return stk_tx

    if "fault" in result:
        # Safaricom gateway fault — usually "Spike arrest violation" (rate
        # limit; the sandbox allows bursts of only 3). Back off for longer
        # before asking again; the callback can still settle it meanwhile.
        cache.set(throttle_key, 1, timeout=RATE_LIMIT_BACKOFF_SECONDS)
        logger.warning("[%s] STK query rate-limited for tx=%s; backing off %ss",
                       log_label, stk_tx.pk, RATE_LIMIT_BACKOFF_SECONDS)
        return stk_tx

    result_code = result.get("ResultCode")
    if result_code is None:
        # errorCode 500.001.1001 covers both "being processed" (keep
        # waiting) and "does not exist" (the prompt expired unanswered and
        # Safaricom purged it — no result is ever coming).
        error_message = (result.get("errorMessage") or "").lower()
        if "not exist" in error_message:
            _fail(stk_tx, None, "Payment prompt timed out (expired unanswered).", log_label)
        return stk_tx

    result_desc = result.get("ResultDesc") or ""
    lowered = result_desc.lower()
    # Queried soon after the push, M-Pesa can answer a non-zero code whose
    # text says it's still processing — not a decline.
    if ("still" in lowered and "process" in lowered) or "pending" in lowered:
        return stk_tx

    if str(result_code) == "0":
        # Paid — the callback will credit it (it carries the receipt). Remember
        # the verdict so the app can show success instead of waiting on it.
        cache.set(_paid_key(stk_tx), 1, timeout=24 * 3600)
        logger.info("[%s] tx=%s confirmed paid via STK query", log_label, stk_tx.pk)
        if age >= timezone.timedelta(seconds=CALLBACK_GRACE_SECONDS):
            _credit_from_query(stk_tx, log_label)
        return stk_tx

    try:
        code = int(result_code)
    except (TypeError, ValueError):
        code = None
    _fail(stk_tx, code, result_desc or "Payment failed", log_label)
    return stk_tx


def _reconcile_kopokopo(stk_tx, log_label):
    """
    Kopo Kopo's status query returns the full result — real M-Pesa receipt
    included — so a paid push is credited straight away through the callback's
    own task (no provisional receipt), and a failed one is marked failed.
    """
    from integrations.models.kopokopo_config import TenantKopoKopoConfig
    from integrations.services.kopokopo_payments import stk_callback_data
    from integrations.services.kopokopo_service import KopoKopoClient

    config = TenantKopoKopoConfig.active()
    if config is None:
        return stk_tx
    try:
        data = KopoKopoClient(config).incoming_payment(stk_tx.checkout_request_id)
    except Exception as exc:
        logger.warning("[%s] Kopo Kopo status query failed for tx=%s: %s", log_label, stk_tx.pk, exc)
        return stk_tx
    callback_data = stk_callback_data(((data or {}).get("data") or {}).get("attributes"))
    if callback_data is None:
        return stk_tx
    if callback_data["ResultCode"] == 0:
        cache.set(_paid_key(stk_tx), 1, timeout=24 * 3600)
        lock = f"stk:credit-queued:{connection.schema_name}:{type(stk_tx).__name__}:{stk_tx.pk}"
        if cache.add(lock, 1, timeout=10 * 60):
            from ussd.tasks.process_stk_repayment import process_stk_repayment_task
            process_stk_repayment_task.delay(checkout_request_id=stk_tx.checkout_request_id,
                                             callback_data=callback_data, schema_name=connection.schema_name)
            logger.info("[%s] tx=%s confirmed paid by Kopo Kopo status query", log_label, stk_tx.pk)
        return stk_tx
    _fail(stk_tx, callback_data["ResultCode"], callback_data["ResultDesc"], log_label)
    return stk_tx


def _credit_from_query(stk_tx, log_label):
    """Credit a query-confirmed payment whose callback hasn't come, via the
    callback's own task (allocation + ledger in one atomic block, guarded
    against duplicates). Queued at most once per push."""
    lock = f"stk:credit-queued:{connection.schema_name}:{type(stk_tx).__name__}:{stk_tx.pk}"
    if not cache.add(lock, 1, timeout=10 * 60):
        return
    from ussd.tasks.process_stk_repayment import process_stk_repayment_task

    callback_data = {
        "ResultCode": 0,
        "ResultDesc": "Confirmed by M-Pesa STK query (callback not received)",
        "CallbackMetadata": {"Item": [
            {"Name": "MpesaReceiptNumber", "Value": f"{PROVISIONAL_RECEIPT_PREFIX}{stk_tx.checkout_request_id}"},
            {"Name": "Amount", "Value": float(stk_tx.amount)},
        ]},
    }
    process_stk_repayment_task.delay(
        checkout_request_id=stk_tx.checkout_request_id,
        callback_data=callback_data,
        schema_name=connection.schema_name,
    )
    logger.warning(
        "[%s] tx=%s: no callback %ss after M-Pesa confirmed payment — crediting from STK query "
        "(provisional receipt; a late callback will replace it)",
        log_label, stk_tx.pk, CALLBACK_GRACE_SECONDS,
    )


def sweep_pending(log_label: str = "STKSweep") -> int:
    """Run reconcile_pending() over the current schema's recent PROCESSING
    pushes — for members who closed the app before it finished polling.
    Returns how many were looked at."""
    from finance.models.mpesa_stk_transaction import MpesaSTKTransaction

    now = timezone.now()
    pending = MpesaSTKTransaction.objects.filter(
        status=MpesaSTKTransaction.TransactionStatus.PROCESSING,
        created_at__lte=now - timezone.timedelta(seconds=CALLBACK_GRACE_SECONDS),
        created_at__gte=now - timezone.timedelta(seconds=QUERY_GIVE_UP_SECONDS),
    )
    count = 0
    for stk_tx in pending:
        reconcile_pending(stk_tx, log_label=log_label)
        count += 1
    return count


def _fail(stk_tx, result_code, result_description, log_label):
    with transaction.atomic():
        # The real callback may have landed since we read the row.
        stk_tx.refresh_from_db()
        if stk_tx.status != type(stk_tx).TransactionStatus.PROCESSING:
            return
        stk_tx.mark_failed(result_code=result_code, result_description=result_description)
    logger.info(
        "[%s] tx=%s marked FAILED via STK query (code=%s): %s",
        log_label, stk_tx.pk, result_code, result_description,
    )
