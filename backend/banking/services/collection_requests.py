"""
Request to pay (collections_request, e.g. MTN MoMo): staff send a payment
prompt to a client's phone from the loan page; the client approves it with
their PIN.

    start(conn, loan, amount, phone, by)   validate, record a CollectionRequest, send it
    refresh(request)                       ask the provider for the outcome and apply it
    refresh_pending(conn)                  the same for every open request (the poll task)

Only the provider's own API answer (check_request) moves money — a callback
just triggers refresh(). A confirmed request becomes an IncomingPayment
through record_incoming(), so it posts to the loan exactly like a bank or
paybill payment (deduped on the provider's transaction id), or waits in
Suspense if the loan can't take it any more.
"""
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection as db_connection, transaction
from django.utils import timezone

from banking.models import BankConnection, CollectionRequest
from banking.providers.base import IncomingPayment, ProviderError, RequestResult

logger = logging.getLogger("banking.collection_requests")

REPAYABLE = ("Disbursed", "Active")
KEEP_CHECKING = timedelta(hours=24)     # a late "paid" is still money we must record
CHECK_EVERY = timedelta(seconds=50)


def can_request(conn) -> bool:
    cls = conn.provider_class
    return bool(cls and cls.available and conn.is_active and conn.collections_enabled
                and "collections_request" in cls.capabilities)


def request_connections():
    return [c for c in BankConnection.objects.filter(is_active=True, collections_enabled=True) if can_request(c)]


def callback_url(request):
    domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
    return (f"https://{domain}/banking/hooks/{db_connection.schema_name}/"
            f"{request.connection.callback_token}/request/{request.id}/")


def start(conn, loan, *, amount, phone="", requested_by=None):
    """Validate and send a payment prompt. Returns the CollectionRequest; raises ValidationError."""
    from members.utils.normalize_phone import normalize_phone
    from settings.utils import tenant_currency_code

    if not can_request(conn):
        raise ValidationError("This account can't send payment prompts.")
    if loan.payment_complete or loan.loan_status not in REPAYABLE:
        raise ValidationError("This loan isn't open for repayment.")
    try:
        amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter a valid amount.")
    if amount < 1 or amount != amount.to_integral_value():
        raise ValidationError("Enter a whole amount of at least 1.")
    outstanding = loan.outstanding_balance or Decimal("0")
    if amount > outstanding:
        raise ValidationError(f"Amount is more than the outstanding balance of {outstanding:,.2f}.")

    number = normalize_phone(str(phone or "").strip() or loan.applicant.phone_number or "")
    if not number.startswith("+"):
        raise ValidationError("Enter a valid phone number." if phone else
                              "This client has no valid phone number on file. Enter the number to send the prompt to.")

    request = CollectionRequest.objects.create(
        connection=conn, loan=loan, phone=number[:20], amount=amount,
        currency=tenant_currency_code(), account_reference=loan.application_ref[:64], requested_by=requested_by,
    )
    try:
        result = conn.client().request_payment(request, callback_url(request))
    except ProviderError as e:
        _finish(request, CollectionRequest.Status.FAILED, e.code, str(e))
        raise ValidationError(str(e))
    except Exception:
        logger.exception("[Request to pay] %s crashed while sending", request.id)
        # Can't tell whether it left: keep it open, the checks will settle it.
        return request
    if result.status == RequestResult.FAILED:
        _finish(request, CollectionRequest.Status.FAILED, result.code, result.message)
        raise ValidationError(result.message or "The payment prompt wasn't accepted.")
    _audit(request, f"Payment prompt for {request.currency} {amount:,.0f} sent to {request.phone} "
                    f"via {conn.display_name}.")
    return request


def refresh(request):
    """Ask the provider about one request and apply what it says. Returns the request."""
    if request.status == CollectionRequest.Status.COMPLETED:
        return request
    try:
        result = request.connection.client().check_request(request)
    except ProviderError as e:
        logger.warning("[Request to pay] Couldn't check %s: %s", request.id, e)
        CollectionRequest.objects.filter(pk=request.pk).update(checked_at=timezone.now())
        return request
    return apply_result(request.pk, result)


def apply_result(request_id, result):
    with transaction.atomic():
        request = CollectionRequest.objects.select_for_update().select_related("connection").get(pk=request_id)
        request.checked_at = timezone.now()
        if request.status in (CollectionRequest.Status.COMPLETED, CollectionRequest.Status.FAILED):
            request.save(update_fields=["checked_at"])
            return request

        if result.status == RequestResult.COMPLETED:
            from banking.services.collections import record_incoming
            payment = IncomingPayment(
                bank_reference=(result.provider_transaction_id or f"RTP-{request.id}")[:64],
                secondary_reference=str(request.id)[:64],
                amount=result.amount or request.amount,
                # The provider's sandbox uses a test currency; the books use ours.
                currency=request.currency,
                received_at=timezone.now(),
                account_reference=request.account_reference,
                payer_phone=request.phone,
                payment_mode="REQUEST_TO_PAY",
                raw=result.raw,
            )
            txn, _ = record_incoming(request.connection, payment)
            request.status = CollectionRequest.Status.COMPLETED
            request.provider_transaction_id = (result.provider_transaction_id or "")[:64]
            request.transaction = txn
            request.completed_at = timezone.now()
            request.raw = result.raw or {}
            request.save(update_fields=["status", "provider_transaction_id", "transaction", "completed_at", "raw",
                                        "checked_at"])
            logger.info("[Request to pay] %s paid → %s (%s)", request.id, txn.bank_reference, txn.status)
            return request

        if result.status == RequestResult.FAILED:
            expired = result.code in ("EXPIRED", "TIMEOUT")
            request.status = CollectionRequest.Status.EXPIRED if expired else CollectionRequest.Status.FAILED
            request.result_code = (result.code or "")[:40]
            request.result_message = result.message or ""
            request.raw = result.raw or {}
            # Expired can still turn into paid if the provider changes its mind; failed is final.
            if not expired:
                request.completed_at = timezone.now()
            request.save(update_fields=["status", "result_code", "result_message", "raw", "completed_at",
                                        "checked_at"])
            return request

        expiry = timedelta(minutes=request.connection.provider_class.request_expiry_minutes)
        if request.status == CollectionRequest.Status.PENDING and timezone.now() - request.created_at > expiry:
            request.status = CollectionRequest.Status.EXPIRED
            request.result_message = "No answer from the client yet."
        request.save(update_fields=["status", "result_message", "checked_at"])
        return request


def refresh_pending(conn):
    """Check every open request on a connection (the poll task). Returns how many were paid."""
    now = timezone.now()
    open_requests = CollectionRequest.objects.filter(
        connection=conn, status__in=(CollectionRequest.Status.PENDING, CollectionRequest.Status.EXPIRED),
        created_at__gte=now - KEEP_CHECKING, created_at__lte=now - timedelta(seconds=20),
    ).select_related("connection")
    paid = 0
    for request in open_requests:
        if request.checked_at and now - request.checked_at < CHECK_EVERY:
            continue
        paid += int(refresh(request).status == CollectionRequest.Status.COMPLETED)
    return paid


def _finish(request, status, code="", message=""):
    request.status = status
    request.result_code = (code or "")[:40]
    request.result_message = message or ""
    request.completed_at = timezone.now()
    request.save(update_fields=["status", "result_code", "result_message", "completed_at"])


def _audit(request, description):
    try:
        from loans.models.loan_audit_log import LoanAuditLog
        LoanAuditLog.record(loan=request.loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=description, metadata={"collection_request": str(request.id)})
    except Exception:
        logger.exception("[Request to pay] audit log failed for %s", request.id)


def phone_hint(phone):
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    return f"0{digits[-9]}•• ••• {digits[-3:]}" if len(digits) >= 9 else ""


def status_payload(request) -> dict:
    """For the loan page's prompt dialog: same shape as the M-Pesa STK status."""
    S = CollectionRequest.Status
    payload = {"id": str(request.id), "amount": str(request.amount), "phone_hint": phone_hint(request.phone)}
    wallet = request.connection.provider_class.wallet_name if request.connection.provider_class else "mobile money"
    if request.status == S.COMPLETED:
        posted = request.transaction and request.transaction.status == "posted"
        payload.update(status="completed", reason="completed", title="Payment successful",
                       message="The repayment was posted to the loan." if posted else
                       "Received. It's waiting in Reconciliation to be assigned.")
    elif request.status == S.FAILED:
        payload.update(status="failed", reason=request.result_code or "failed", title="Payment not made",
                       message=request.result_message or "The payment didn't go through.")
    elif request.status == S.EXPIRED:
        payload.update(status="unknown", reason="no_reply", title="No answer yet",
                       message=request.result_message or "The client didn't approve the prompt. "
                       "If they pay later, it's recorded automatically.")
    else:
        payload.update(status="processing", reason="pending", title="Check your phone",
                       message=f"Approve the {wallet} prompt with your PIN.")
    return payload
