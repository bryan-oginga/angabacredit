import logging

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.api.views.paystack_views import _clamp_months, _new_reference
from billing.models import PaystackTransaction
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from billing.plan_change import (
    PlanChangeError,
    cancel_scheduled_change,
    open_plan_change_invoice,
    quote_plan_change,
    schedule_downgrade,
    self_serve_plans,
    switch_plan,
)
from subscriptions.models.client_subscription import ClientSubscription
from subscriptions.models.subscription_plans import SubscriptionPlan
from tenant_accounts.permissions.staff import IsBusinessAdmin

logger = logging.getLogger('billing')


def _quote_json(quote):
    return {
        **quote,
        "monthly_price": str(quote["monthly_price"]),
        "amount": str(quote["amount"]),
        "effective_date": quote["effective_date"].isoformat() if quote["effective_date"] else None,
    }


class BillingPlanChangeView(APIView):
    """
    /api/v1/billing/plan-change/ — a business admin changing their own plan.

    GET     the plans they can pick, each with a quote (cost, when it lands)
            for the chosen ?months= (used when the paid period has run out).
    POST    { plan_id, months, email, callback_url } — make the change:
            free changes (trial, downgrade) happen here; paid ones (upgrade,
            renew) open an invoice and switch on payment — Kenyan lenders get
            the invoice back to pay by M-Pesa, others a Paystack authorization_url.
    DELETE  cancel a scheduled downgrade.

    See billing.plan_change for the rules.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def _subscription(self, request):
        return (
            ClientSubscription.objects.select_related('plan', 'pending_plan', 'client')
            .filter(client=request.tenant).first()
        )

    def get(self, request):
        sub = self._subscription(request)
        if sub is None:
            return Response({"success": False, "message": "No subscription found."}, status=404)
        months = _clamp_months(request.query_params.get('months'))

        plans = []
        for plan in self_serve_plans():
            row = {
                "id": plan.pk,
                "name": plan.name,
                "description": plan.description,
                "monthly_price": str(plan.price_in(sub.currency, "monthly")),
                "currency": sub.currency,
                "is_current": plan.pk == sub.plan_id,
                "is_pending": plan.pk == sub.pending_plan_id,
                "self_serve": True,
                "quote": None,
            }
            try:
                row["quote"] = _quote_json(quote_plan_change(sub, plan, months=months))
            except PlanChangeError:
                pass
            plans.append(row)
        enterprise = SubscriptionPlan.objects.filter(name="Enterprise", is_active=True).first()
        if enterprise is not None:
            plans.append({
                "id": enterprise.pk,
                "name": enterprise.name,
                "description": enterprise.description,
                "monthly_price": None,
                "is_current": enterprise.pk == sub.plan_id,
                "is_pending": False,
                "self_serve": False,
                "quote": None,
            })

        return Response({"success": True, "data": {
            "current_plan": sub.plan.name,
            "is_trial": sub.is_trial,
            "next_billing_date": sub.next_billing_date,
            "pending_plan": sub.pending_plan.name if sub.pending_plan else None,
            "pending_plan_date": sub.pending_plan_date,
            "plans": plans,
        }})

    def post(self, request):
        sub = self._subscription(request)
        if sub is None:
            return Response({"success": False, "message": "No subscription found."}, status=404)
        plan = SubscriptionPlan.objects.filter(pk=request.data.get('plan_id'), is_active=True).first()
        if plan is None:
            return Response({"success": False, "message": "Plan not found."}, status=404)
        months = _clamp_months(request.data.get('months'))

        try:
            quote = quote_plan_change(sub, plan, months=months)
        except PlanChangeError as exc:
            return Response({"success": False, "message": str(exc)}, status=400)

        kind = quote["kind"]
        if not quote["requires_payment"]:
            with transaction.atomic():
                if kind == "cancel_downgrade":
                    cancel_scheduled_change(sub)
                    message = f"Scheduled change cancelled — you stay on {plan.name}."
                elif kind == "downgrade":
                    schedule_downgrade(sub, plan)
                    message = f"You'll move to {plan.name} on {sub.pending_plan_date:%d %b %Y}."
                else:  # an upgrade with nothing left to pay
                    switch_plan(sub, plan)
                    message = f"You're now on {plan.name}."
            logger.info("[PlanChange] %s: %s (%s -> %s)", request.tenant.schema_name, kind, quote["current_plan"], plan.name)
            return Response({"success": True, "message": message, "data": {"kind": kind}})

        from billing.checkout import invoice_json
        from billing.mpesa import pays_with_mpesa

        if pays_with_mpesa(request.tenant):
            # Kenyan lenders pay the invoice by M-Pesa (prompt or paybill) next;
            # the plan switches once it is paid.
            invoice = open_plan_change_invoice(sub, quote)
            logger.info("[PlanChange] %s: %s to %s — invoice %s (M-Pesa)",
                        request.tenant.schema_name, kind, plan.name, invoice.invoice_number)
            return Response({
                "success": True,
                "message": "Pay the invoice to complete the change.",
                "data": {"kind": kind, "invoice": invoice_json(invoice)},
            }, status=status.HTTP_201_CREATED)

        email = (request.data.get('email') or '').strip()
        callback_url = (request.data.get('callback_url') or '').strip()
        if not email:
            return Response({"success": False, "message": "Email is required."}, status=400)
        if not callback_url:
            return Response({"success": False, "message": "callback_url is required."}, status=400)

        from billing.services import PlatformPaystackService

        invoice = open_plan_change_invoice(sub, quote)
        amount = invoice.amount_due
        reference = _new_reference()
        try:
            result = PlatformPaystackService().initialize_transaction(
                email=email,
                amount=amount,
                reference=reference,
                callback_url=callback_url,
                currency=invoice.currency or "KES",
                metadata={"invoice_number": invoice.invoice_number, "account_number": request.tenant.account_number},
            )
        except Exception as exc:
            logger.error(f"[PlanChange] Paystack init failed for {request.tenant.account_number}: {exc}")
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
            client=request.tenant,
            invoice=invoice,
            currency=invoice.currency or "KES",
            email=email,
            amount=amount,
            reference=data.get('reference', reference),
            authorization_url=data.get('authorization_url'),
            status=PaystackTransaction.PROCESSING,
        )
        logger.info(
            "[PlanChange] %s: %s to %s — invoice %s, reference %s",
            request.tenant.schema_name, kind, plan.name, invoice.invoice_number, txn.reference,
        )
        return Response({
            "success": True,
            "message": "Redirecting to Paystack checkout.",
            "data": {"kind": kind, "reference": txn.reference, "authorization_url": txn.authorization_url},
        }, status=status.HTTP_201_CREATED)

    def delete(self, request):
        sub = self._subscription(request)
        if sub is None or sub.pending_plan_id is None:
            return Response({"success": False, "message": "No plan change is scheduled."}, status=400)
        with transaction.atomic():
            cancel_scheduled_change(sub)
        return Response({"success": True, "message": f"Scheduled change cancelled — you stay on {sub.plan.name}."})
