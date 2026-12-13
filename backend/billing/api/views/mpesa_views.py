from decimal import ROUND_CEILING, Decimal
"""
M-Pesa billing for Kenyan lenders — see billing/mpesa.py for how it fits.

    POST /api/v1/billing/checkout/                    open the invoice to pay
    POST /api/v1/billing/invoices/<pk>/mpesa/         send an STK prompt for it
    GET  /api/v1/billing/mpesa/<checkout_id>/status/  poll that prompt
    POST /integrations/billing-mpesa/stk-callback/    Safaricom → STK result
    POST /integrations/billing-mpesa/c2b/             Brilio → forwarded paybill payment
"""
import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.checkout import CheckoutError, invoice_json, renewal_invoice, subscribe_invoice
from billing.models import BillingSTKTransaction, MpesaBillingPayment
from billing.mpesa import PlatformMpesaService, paybill_number, settle_mpesa_payment
from invoicing.models import Invoice
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from tenant_accounts.permissions.staff import IsBusinessAdmin
from subscriptions.models.subscription_plans import SubscriptionPlan

logger = logging.getLogger("billing")

_ACCEPTED = {"ResultCode": 0, "ResultDesc": "Accepted"}


def _pay_details(client, invoice):
    return {
        "invoice": invoice_json(invoice),
        "paybill": paybill_number(),
        "account_number": client.account_number,
        "stk_enabled": PlatformMpesaService().is_configured(),
    }


class BillingCheckoutView(APIView):
    """
    Open (or reuse) the invoice a Kenyan lender is about to pay, and return
    what they need to pay it by prompt or paybill. Body is one of:
      { "kind": "subscribe", "plan_id", "billing_cycle", "months" }  — lockout screen
      { "kind": "renew", "months", "invoice_id"? }                   — pay ahead / pay invoice
    Plan changes open their invoice through /billing/plan-change/.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request):
        client = request.tenant
        kind = request.data.get("kind", "renew")
        try:
            if kind == "subscribe":
                plan = SubscriptionPlan.objects.filter(pk=request.data.get("plan_id"), is_active=True).first()
                if plan is None:
                    return Response({"success": False, "message": "Plan not found or inactive."}, status=404)
                invoice = subscribe_invoice(client, plan, request.data.get("billing_cycle", "monthly"),
                                            request.data.get("months"))
            elif kind == "renew":
                invoice = renewal_invoice(client, request.data.get("months"), request.data.get("invoice_id"))
            else:
                return Response({"success": False, "message": "kind must be 'subscribe' or 'renew'."}, status=400)
        except CheckoutError as exc:
            return Response({"success": False, "message": str(exc)}, status=exc.status)
        return Response({"success": True, "data": _pay_details(client, invoice)}, status=201)


class BillingInvoiceMpesaView(APIView):
    """Send an M-Pesa prompt for an unpaid invoice. Body: { phone_number }.

    Always for the full balance (rounded up to whole shillings) — subscriptions
    are paid in full, not in parts. Any `amount` sent is ignored. (Money that
    arrives short via the paybill is still recorded against the invoice; it
    just can't be asked for.)"""
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request, pk):
        client = request.tenant
        invoice = Invoice.objects.filter(pk=pk, client=client, is_paid=False).first()
        if invoice is None:
            return Response({"success": False, "message": "Invoice not found or already paid."}, status=404)
        from billing.checkout import align_invoice_currency
        align_invoice_currency(invoice)
        phone = (request.data.get("phone_number") or "").strip()
        if not phone:
            return Response({"success": False, "message": "Enter the M-Pesa phone number to prompt."}, status=400)

        if (invoice.currency or "KES") != "KES":
            return Response({"success": False,
                             "message": f"This invoice is in {invoice.currency}; pay it by card or mobile money (Paystack)."},
                            status=400)

        amount = invoice.balance_due.quantize(Decimal("1"), rounding=ROUND_CEILING)

        service = PlatformMpesaService()
        if not service.is_configured():
            return Response({
                "success": False,
                "message": f"M-Pesa prompts aren't available right now — pay via Paybill {paybill_number()}, "
                           f"account {client.account_number}.",
            }, status=503)
        try:
            phone, result = service.stk_push(
                phone_number=phone, amount=amount, account_reference=client.account_number,
                description="LendPoint",
            )
        except ValueError:
            return Response({"success": False, "message": "That phone number doesn't look right."}, status=400)
        except Exception:
            logger.exception("[BillingMpesa] STK push failed for invoice %s", invoice.invoice_number)
            return Response({"success": False, "message": "Couldn't reach M-Pesa. Try again, or pay via Paybill."},
                            status=502)

        if str(result.get("ResponseCode")) != "0":
            message = result.get("errorMessage") or result.get("ResponseDescription") or "M-Pesa rejected the request."
            return Response({"success": False, "message": message}, status=400)

        txn = BillingSTKTransaction.objects.create(
            client=client, invoice=invoice, phone_number=phone, amount=amount,
            checkout_request_id=result["CheckoutRequestID"], merchant_request_id=result.get("MerchantRequestID", ""),
            status=BillingSTKTransaction.PROCESSING, response_code=str(result.get("ResponseCode")),
            response_description=result.get("ResponseDescription"), customer_message=result.get("CustomerMessage"),
        )
        logger.info("[BillingMpesa] Prompt sent: client=%s invoice=%s checkout=%s",
                    client.schema_name, invoice.invoice_number, txn.checkout_request_id)
        return Response({
            "success": True,
            "message": "Check your phone and enter your M-Pesa PIN.",
            "data": {"checkout_request_id": txn.checkout_request_id},
        }, status=201)


class BillingMpesaStatusView(APIView):
    """Poll an STK prompt. Also reports paid when the invoice was settled some other way (e.g. paybill)."""
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request, checkout_id):
        txn = (BillingSTKTransaction.objects.select_related("invoice")
               .filter(checkout_request_id=checkout_id, client=request.tenant).first())
        if txn is None:
            return Response({"success": False, "message": "Prompt not found."}, status=404)
        paid = txn.invoice.is_paid
        # A part payment completes the prompt but leaves the invoice open with a balance.
        part = not paid and txn.status == BillingSTKTransaction.COMPLETED
        return Response({"success": True, "data": {
            "status": "COMPLETED" if paid else txn.status,
            "is_successful": paid or part,
            "is_terminal": paid or part or txn.status in (BillingSTKTransaction.FAILED, BillingSTKTransaction.TIMEOUT),
            "mpesa_receipt": txn.mpesa_receipt or (txn.invoice.payment_reference if paid else None),
            "result_description": txn.result_description,
            "invoice_paid": paid,
            "amount_paid": str(txn.invoice.amount_paid),
            "balance_due": str(txn.invoice.balance_due),
        }})


@method_decorator(csrf_exempt, name="dispatch")
class BillingSTKCallbackView(View):
    """Safaricom's STK result. Public (PUBLIC_PATHS '/integrations/'); always acknowledged."""

    def dispatch(self, request, *args, **kwargs):
        if request.method in ("HEAD", "GET"):
            return JsonResponse(_ACCEPTED)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        try:
            callback = json.loads(request.body.decode("utf-8"))["Body"]["stkCallback"]
            checkout_id = callback["CheckoutRequestID"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            logger.error("[BillingMpesa] Malformed STK callback")
            return JsonResponse(_ACCEPTED)

        txn = (BillingSTKTransaction.objects.select_related("client", "invoice")
               .filter(checkout_request_id=checkout_id).first())
        if txn is None:
            logger.warning("[BillingMpesa] STK callback for unknown checkout %s", checkout_id)
            return JsonResponse(_ACCEPTED)
        if txn.is_terminal:
            return JsonResponse(_ACCEPTED)

        code = callback.get("ResultCode")
        if str(code) != "0":
            txn.mark_failed(result_code=code, result_description=callback.get("ResultDesc", "Payment not completed"))
            logger.info("[BillingMpesa] Prompt %s not completed: %s", checkout_id, callback.get("ResultDesc"))
            return JsonResponse(_ACCEPTED)

        items = {i.get("Name"): i.get("Value") for i in callback.get("CallbackMetadata", {}).get("Item", [])}
        receipt = str(items.get("MpesaReceiptNumber") or "")
        txn.mark_completed(result_code=code, result_description=callback.get("ResultDesc", ""),
                           mpesa_receipt=receipt or None)
        if receipt:
            settle_mpesa_payment(
                receipt=receipt, amount=items.get("Amount") or txn.amount, source=MpesaBillingPayment.SOURCE_STK,
                account_reference=txn.client.account_number, msisdn=str(items.get("PhoneNumber") or txn.phone_number),
                client=txn.client, invoice=txn.invoice, raw=callback,
            )
        return JsonResponse(_ACCEPTED)


@method_decorator(csrf_exempt, name="dispatch")
class BillingC2BForwardView(View):
    """
    A paybill (C2B) confirmation for a LendPoint account number, forwarded by
    Brilio's bulk portal, which owns the shared paybill's C2B URL. The body is
    Safaricom's confirmation payload, signed: header X-Forward-Signature =
    hex HMAC-SHA256 of the raw body with PLATFORM_C2B_FORWARD_SECRET.
    """

    def post(self, request, *args, **kwargs):
        secret = getattr(settings, "PLATFORM_C2B_FORWARD_SECRET", "")
        if not secret:
            logger.error("[BillingMpesa] PLATFORM_C2B_FORWARD_SECRET not set — rejecting forwarded C2B")
            return JsonResponse({"ok": False, "error": "not configured"}, status=503)
        expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, request.headers.get("X-Forward-Signature", "")):
            logger.warning("[BillingMpesa] Forwarded C2B with a bad signature")
            return JsonResponse({"ok": False, "error": "bad signature"}, status=403)
        try:
            payload = json.loads(request.body.decode("utf-8"))
            receipt = str(payload["TransID"]).strip()
            amount = payload["TransAmount"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            return JsonResponse({"ok": False, "error": "malformed"}, status=400)

        name = " ".join(filter(None, [payload.get("FirstName"), payload.get("MiddleName"), payload.get("LastName")]))
        record = settle_mpesa_payment(
            receipt=receipt, amount=amount, source=MpesaBillingPayment.SOURCE_C2B,
            account_reference=str(payload.get("BillRefNumber") or ""), msisdn=str(payload.get("MSISDN") or ""),
            payer_name=name, raw=payload,
        )
        return JsonResponse({"ok": True, "status": record.status if record else "DUPLICATE"})
