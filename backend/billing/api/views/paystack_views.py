import hashlib
import hmac
import json
import logging
import uuid

from django.conf import settings
from django.http import JsonResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

# Billing is the lender's own LendPoint account: business admins only —
# never borrowers, investors or other staff.
from lendpoint.common.permissions.base import HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin

from invoicing.models import Invoice
from subscriptions.models.subscription_plans import SubscriptionPlan
from billing.models import PaystackTransaction
from billing.checkout import CheckoutError, clamp_months as _clamp_months, renewal_invoice, subscribe_invoice

logger = logging.getLogger('billing')


def _new_reference():
    return f"LP-{uuid.uuid4().hex[:20]}"




def mpesa_only_response(client):
    """Kenyan lenders pay with M-Pesa — Paystack is only for lenders outside Kenya."""
    from billing.mpesa import pays_with_mpesa
    if pays_with_mpesa(client):
        return Response(
            {"success": False, "message": "Pay with M-Pesa — use the M-Pesa prompt or the paybill on your Billing page."},
            status=400,
        )
    return None


class BillingSubscribePaystackView(APIView):
    """
    POST /api/v1/billing/subscribe/paystack/

    Reachable while suspended (same ALLOWED_WHEN_SUSPENDED allowlist under
    /api/v1/billing/) — this is the lockout-screen "choose a plan and pay"
    path. Opens an invoice for the chosen plan and initializes a Paystack
    transaction, returning the hosted checkout `authorization_url` for the
    frontend to redirect to.

    Deliberately does NOT touch ClientSubscription.end_date/next_billing_date/
    is_trial/subscription_status here — those only change in
    billing.tasks.process_paystack_event once Paystack actually confirms the
    charge. Setting them optimistically at invoice-creation time meant an
    abandoned checkout still silently extended the billing period. The plan
    is the same: it goes on the invoice (target_plan) and only becomes the
    subscription's plan — with that plan's features — once payment is
    confirmed (billing.services.apply_invoice_payment). Switching it here let
    an abandoned checkout change the plan without paying.

    Body: { plan_id, billing_cycle ("monthly"|"yearly"), months (optional,
    monthly cycle only, default 1), email, callback_url }
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request):
        from billing.services import PlatformPaystackService

        client = request.tenant
        blocked = mpesa_only_response(client)
        if blocked:
            return blocked

        plan_id = request.data.get('plan_id')
        billing_cycle = request.data.get('billing_cycle', 'monthly')
        email = request.data.get('email', '').strip()
        callback_url = request.data.get('callback_url', '').strip()

        if not plan_id:
            return Response({"success": False, "message": "plan_id is required."}, status=400)
        if not email:
            return Response({"success": False, "message": "Email is required."}, status=400)
        if not callback_url:
            return Response({"success": False, "message": "callback_url is required."}, status=400)

        try:
            plan = SubscriptionPlan.objects.get(pk=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            return Response({"success": False, "message": "Plan not found or inactive."}, status=404)
        try:
            invoice = subscribe_invoice(client, plan, billing_cycle, request.data.get('months'))
        except CheckoutError as exc:
            return Response({"success": False, "message": str(exc)}, status=exc.status)
        amount = invoice.amount_due

        reference = _new_reference()

        try:
            paystack = PlatformPaystackService()
            result = paystack.initialize_transaction(
                email=email,
                amount=amount,
                reference=reference,
                callback_url=callback_url,
                currency=invoice.currency or "KES",
                metadata={"invoice_number": invoice.invoice_number, "account_number": client.account_number},
            )
        except Exception as exc:
            logger.error(f"[BillingSubscribePaystack] Init failed for client {client.account_number}: {exc}")
            return Response(
                {"success": False, "message": "Payment initiation failed. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not result.get('status'):
            return Response(
                {"success": False, "message": result.get('message', 'Payment request rejected.')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = result.get('data', {})
        txn = PaystackTransaction.objects.create(
            client=client,
            invoice=invoice,
            currency=invoice.currency or "KES",
            email=email,
            amount=amount,
            reference=data.get('reference', reference),
            authorization_url=data.get('authorization_url'),
            status=PaystackTransaction.PROCESSING,
        )

        logger.info(
            f"[BillingSubscribePaystack] Initiated for client={client.schema_name} "
            f"plan={plan.name} invoice={invoice.invoice_number} reference={txn.reference}"
        )

        return Response({
            "success": True,
            "message": "Redirecting to Paystack checkout.",
            "data": {
                "reference": txn.reference,
                "authorization_url": txn.authorization_url,
            },
        }, status=status.HTTP_201_CREATED)


class BillingRenewPaystackView(APIView):
    """
    POST /api/v1/billing/renew/paystack/

    Self-service "pay ahead / pay for multiple months" from the tenant
    portal's Billing page — used by an already-active tenant, not just a
    locked-out one. Stays on the client's current plan (no plan_id) and
    lets them cover 1-24 months in a single Paystack charge.

    Body: { months (default 1), email, callback_url, invoice_id (optional) }

    If invoice_id names an existing unpaid invoice for this client (e.g. the
    one billing.tasks.generate_upcoming_invoices creates ahead of the due
    date), it's updated in place to the chosen months/amount and paid —
    avoids leaving a stale 1-month invoice sitting unpaid next to a new one.
    Otherwise a fresh invoice is created against the current plan.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request):
        from billing.services import PlatformPaystackService

        client = request.tenant
        blocked = mpesa_only_response(client)
        if blocked:
            return blocked

        email = request.data.get('email', '').strip()
        callback_url = request.data.get('callback_url', '').strip()
        if not email:
            return Response({"success": False, "message": "Email is required."}, status=400)
        if not callback_url:
            return Response({"success": False, "message": "callback_url is required."}, status=400)

        try:
            invoice = renewal_invoice(client, request.data.get('months'), request.data.get('invoice_id'))
        except CheckoutError as exc:
            return Response({"success": False, "message": str(exc)}, status=exc.status)
        amount = invoice.balance_due   # a part-paid invoice is cleared by its balance
        months = invoice.billing_period_months

        reference = _new_reference()

        try:
            paystack = PlatformPaystackService()
            result = paystack.initialize_transaction(
                email=email,
                amount=amount,
                reference=reference,
                callback_url=callback_url,
                currency=invoice.currency or "KES",
                metadata={"invoice_number": invoice.invoice_number, "account_number": client.account_number},
            )
        except Exception as exc:
            logger.error(f"[BillingRenewPaystack] Init failed for client {client.account_number}: {exc}")
            return Response(
                {"success": False, "message": "Payment initiation failed. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not result.get('status'):
            return Response(
                {"success": False, "message": result.get('message', 'Payment request rejected.')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = result.get('data', {})
        txn = PaystackTransaction.objects.create(
            client=client,
            invoice=invoice,
            currency=invoice.currency or "KES",
            email=email,
            amount=amount,
            reference=data.get('reference', reference),
            authorization_url=data.get('authorization_url'),
            status=PaystackTransaction.PROCESSING,
        )

        logger.info(
            f"[BillingRenewPaystack] Initiated for client={client.schema_name} "
            f"months={months} invoice={invoice.invoice_number} reference={txn.reference}"
        )

        return Response({
            "success": True,
            "message": "Redirecting to Paystack checkout.",
            "data": {
                "reference": txn.reference,
                "authorization_url": txn.authorization_url,
            },
        }, status=status.HTTP_201_CREATED)


class BillingInvoicePaystackView(APIView):
    """
    POST /api/v1/billing/invoices/<pk>/paystack/

    Pays an existing invoice by card/mobile money at its current amount, used
    from the staff billing page's PaymentModal "Pay Now" action. For paying
    an invoice while also changing how many months it covers, use
    BillingRenewPaystackView with invoice_id instead.

    Body: { email, callback_url }
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request, pk):
        from billing.services import PlatformPaystackService

        client = request.tenant
        blocked = mpesa_only_response(client)
        if blocked:
            return blocked
        try:
            invoice = Invoice.objects.get(pk=pk, client=client, is_paid=False)
            from billing.checkout import align_invoice_currency
            align_invoice_currency(invoice)
        except Invoice.DoesNotExist:
            return Response(
                {"success": False, "message": "Invoice not found or already paid."},
                status=status.HTTP_404_NOT_FOUND,
            )

        email = request.data.get('email', '').strip()
        callback_url = request.data.get('callback_url', '').strip()
        if not email:
            return Response({"success": False, "message": "Email is required."}, status=400)
        if not callback_url:
            return Response({"success": False, "message": "callback_url is required."}, status=400)

        reference = _new_reference()

        try:
            paystack = PlatformPaystackService()
            result = paystack.initialize_transaction(
                email=email,
                amount=invoice.balance_due,   # the balance on a part-paid invoice
                reference=reference,
                callback_url=callback_url,
                currency=invoice.currency or "KES",
                metadata={"invoice_number": invoice.invoice_number, "account_number": client.account_number},
            )
        except Exception as exc:
            logger.error(f"[BillingInvoicePaystack] Init failed for invoice {invoice.invoice_number}: {exc}")
            return Response(
                {"success": False, "message": "Payment initiation failed. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not result.get('status'):
            return Response(
                {"success": False, "message": result.get('message', 'Payment request rejected.')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = result.get('data', {})
        txn = PaystackTransaction.objects.create(
            client=client,
            invoice=invoice,
            currency=invoice.currency or "KES",
            email=email,
            amount=invoice.balance_due,
            reference=data.get('reference', reference),
            authorization_url=data.get('authorization_url'),
            status=PaystackTransaction.PROCESSING,
        )

        logger.info(
            f"[BillingInvoicePaystack] Initiated for client={client.schema_name} "
            f"invoice={invoice.invoice_number} reference={txn.reference}"
        )

        return Response({
            "success": True,
            "message": "Redirecting to Paystack checkout.",
            "data": {
                "reference": txn.reference,
                "authorization_url": txn.authorization_url,
            },
        }, status=status.HTTP_201_CREATED)


class BillingPaystackStatusView(APIView):
    """
    GET /api/v1/billing/paystack/<reference>/status/

    Polled by the frontend after the Paystack hosted-checkout redirect
    lands back on the app. If the transaction hasn't been settled by the
    webhook yet, this does a live verify against Paystack itself so the
    UI doesn't have to wait on webhook delivery.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request, reference):
        from billing.services import PlatformPaystackService
        from billing.tasks import process_paystack_event

        client = request.tenant
        try:
            txn = PaystackTransaction.objects.get(reference=reference, client=client)
        except PaystackTransaction.DoesNotExist:
            return Response({"success": False, "message": "Transaction not found."}, status=404)

        if not txn.is_terminal:
            try:
                paystack = PlatformPaystackService()
                result = paystack.verify_transaction(reference)
                if result.get('status'):
                    process_paystack_event(reference, result.get('data', {}))
                    txn.refresh_from_db()
            except Exception:
                logger.exception("[Paystack] Live verify failed for %s", reference)

        return Response({
            "success": True,
            "data": {
                "status": txn.status,
                "is_successful": txn.is_successful,
                "is_terminal": txn.is_terminal,
                "paystack_receipt": txn.paystack_receipt,
                "result_description": txn.gateway_response,
            },
        })


@method_decorator(csrf_exempt, name="dispatch")
class BillingPaystackWebhookView(View):
    """
    Paystack webhook — POST /integrations/billing-paystack/webhook/

    Covered by APITenantMiddleware's PUBLIC_PATHS ('/integrations/'), so no
    tenant/auth headers are required. Signature verified via the
    x-paystack-signature header (HMAC-SHA512 of the raw body, keyed with
    PAYSTACK_SECRET_KEY) per Paystack's webhook spec.
    """

    def dispatch(self, request, *args, **kwargs):
        if request.method in ("HEAD", "GET"):
            return JsonResponse({"status": "ok"})
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        secret = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
        signature = request.headers.get('x-paystack-signature', '')

        if not secret:
            logger.error("[Paystack Webhook] PAYSTACK_SECRET_KEY not configured — rejecting")
            return JsonResponse({"status": "ignored"}, status=200)

        expected = hmac.new(secret.encode(), request.body, hashlib.sha512).hexdigest()
        if not hmac.compare_digest(expected, signature):
            logger.warning("[Paystack Webhook] Signature mismatch — ignoring")
            return JsonResponse({"status": "ignored"}, status=200)

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error("[Paystack Webhook] Malformed JSON body")
            return JsonResponse({"status": "ok"})

        event = body.get("event")
        data = body.get("data", {})
        reference = data.get("reference")

        logger.info("[Paystack Webhook] event=%s reference=%s", event, reference)

        if event == "charge.success" and reference:
            try:
                from billing.tasks import process_paystack_event
                process_paystack_event.apply_async(
                    kwargs={"reference": reference, "verified_data": data},
                    countdown=2,
                )
            except Exception:
                logger.exception("[Paystack Webhook] Failed to enqueue task for reference=%s", reference)

        return JsonResponse({"status": "ok"})
