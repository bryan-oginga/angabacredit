import logging
from datetime import timedelta

from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from rest_framework.permissions import IsAdminUser
from clients.models.client import Client
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.client_subscription import ClientSubscription
from subscriptions.presets import PLAN_PRESETS, slug_for_plan_name
from subscriptions.preset_service import apply_plan_change
from invoicing.models import Invoice
from publicaudit.utils import log_admin_action

logger = logging.getLogger("clients")


def _get_client_or_404(id):
    try:
        return Client.objects.select_related("subscription__plan").get(pk=id)
    except Client.DoesNotExist:
        return None


class ClientSubscriptionView(APIView):
    """
    GET  /api/v1/clients/<id>/subscription/  — current subscription info
    POST /api/v1/clients/<id>/subscription/  — create subscription (for clients with none)
    PATCH /api/v1/clients/<id>/subscription/ — change plan or extend period

    Body for POST/PATCH:
      plan_id      int   — target plan
      is_trial     bool  — whether this is a trial subscription
      billing_cycle str  — "monthly" | "yearly" (POST only)
      extend_days  int   — add this many days to end_date (PATCH only, no plan change)
    """
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        sub = getattr(client, "subscription", None)
        if sub is None:
            return Response({"success": False, "message": "No subscription found for this client."}, status=404)

        return Response({"success": True, "data": _subscription_payload(client, sub)})

    def post(self, request, id):
        """Create a new subscription for a client that has none."""
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if hasattr(client, "subscription") and client.subscription is not None:
            return Response(
                {"success": False, "message": "Client already has a subscription. Use PATCH to change it."},
                status=400,
            )

        plan_id = request.data.get("plan_id")
        is_trial = bool(request.data.get("is_trial", False))
        billing_cycle = request.data.get("billing_cycle", "monthly")

        if not plan_id:
            return Response({"success": False, "message": "plan_id is required."}, status=400)

        try:
            plan = SubscriptionPlan.objects.get(pk=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            return Response({"success": False, "message": "Plan not found or inactive."}, status=404)

        start_date = timezone.now().date()
        if is_trial and plan.is_trial:
            duration = plan.duration_days
        elif billing_cycle == "yearly":
            duration = 365
        else:
            duration = 30

        end_date = start_date + timedelta(days=duration)

        sub = ClientSubscription.objects.create(
            client=client,
            plan=plan,
            start_date=start_date,
            end_date=end_date,
            next_billing_date=end_date,
            is_trial=is_trial,
            subscription_status="active",
        )

        # Keep Client.trial_ends_at in sync for the auto-suspend task
        if is_trial and plan.is_trial:
            client.trial_ends_at = timezone.make_aware(
                timezone.datetime.combine(end_date, timezone.datetime.min.time())
            )
            client.save(update_fields=["trial_ends_at"])

        # A paid plan carries a feature set — apply it (Trial has none).
        plan_notes = []
        plan_slug = slug_for_plan_name(plan.name)
        if plan_slug in PLAN_PRESETS:
            plan_notes = apply_plan_change(client, plan_slug)

        logger.info(
            "[AdminSub] Created subscription for %s — plan=%s trial=%s by %s | %s",
            client.account_number, plan.name, is_trial, request.user.email, "; ".join(plan_notes),
        )
        log_admin_action(
            user=request.user, action="create", request=request,
            content_object=client,
            metadata={"organization_name": client.organization_name, "plan": plan.name, "is_trial": is_trial},
        )
        return Response(
            {"success": True, "message": f"Subscription created: {plan.name}." + (f" ({'; '.join(plan_notes)})" if plan_notes else ""),
             "data": _subscription_payload(client, sub)},
            status=201,
        )

    def patch(self, request, id):
        """Change a client's plan or extend the subscription period."""
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        try:
            sub = ClientSubscription.objects.select_related("plan").get(client=client)
        except ClientSubscription.DoesNotExist:
            return Response(
                {"success": False, "message": "No subscription found. Use POST to create one."},
                status=404,
            )

        plan_id = request.data.get("plan_id")
        extend_days = request.data.get("extend_days")
        is_trial = request.data.get("is_trial")

        changed = []

        # ── Change plan ──────────────────────────────────────────────
        if plan_id:
            try:
                new_plan = SubscriptionPlan.objects.get(pk=plan_id, is_active=True)
            except SubscriptionPlan.DoesNotExist:
                return Response({"success": False, "message": "Plan not found or inactive."}, status=404)

            old_plan_name = sub.plan.name
            sub.plan = new_plan

            # When upgrading from trial to paid: reset trial flag, recalculate end date
            if is_trial is not None:
                sub.is_trial = bool(is_trial)
            elif new_plan.is_trial is False and sub.is_trial:
                sub.is_trial = False

            # Extend end date from today if switching to a non-trial plan
            if not sub.is_trial:
                billing_cycle = request.data.get("billing_cycle", "monthly")
                duration = 365 if billing_cycle == "yearly" else 30
                sub.end_date = timezone.now().date() + timedelta(days=duration)
                sub.next_billing_date = sub.end_date
                # Clear trial lockout on the Client
                if client.trial_ends_at:
                    client.trial_ends_at = None
                    client.save(update_fields=["trial_ends_at"])

            sub.subscription_status = "active"
            changed.append(f"plan {old_plan_name} → {new_plan.name}")

            # Keep Client.plan_slug and TenantFeatures in sync with the new plan —
            # without this, feature flags silently keep reflecting the old plan
            # until someone manually runs backfill_tenant_labels.
            new_plan_slug = slug_for_plan_name(new_plan.name)
            if new_plan_slug in PLAN_PRESETS:
                changed.extend(apply_plan_change(client, new_plan_slug))
            else:
                logger.warning(
                    "[AdminSub] Plan '%s' has no matching preset in PLAN_PRESETS — "
                    "client %s plan_slug/TenantFeatures left unchanged.",
                    new_plan.name, client.account_number,
                )

        # ── Extend period only ───────────────────────────────────────
        if extend_days:
            try:
                extend_days = int(extend_days)
            except (ValueError, TypeError):
                return Response({"success": False, "message": "extend_days must be an integer."}, status=400)

            base = max(sub.end_date, timezone.now().date())
            sub.end_date = base + timedelta(days=extend_days)
            sub.next_billing_date = sub.end_date

            # If trial, also push trial_ends_at forward
            if sub.is_trial and client.trial_ends_at:
                client.trial_ends_at = client.trial_ends_at + timedelta(days=extend_days)
                client.save(update_fields=["trial_ends_at"])

            changed.append(f"extended by {extend_days} days → {sub.end_date}")

        if not changed:
            return Response({"success": False, "message": "Nothing to update. Provide plan_id or extend_days."}, status=400)

        sub.save()
        logger.info(
            "[AdminSub] Updated subscription for %s: %s by %s",
            client.account_number, ", ".join(changed), request.user.email,
        )
        log_admin_action(
            user=request.user, action="update", request=request,
            content_object=client,
            metadata={"organization_name": client.organization_name, "changes": changed},
        )
        # Refresh FK
        sub.refresh_from_db()
        return Response({
            "success": True,
            "message": f"Subscription updated: {', '.join(changed)}.",
            "data": _subscription_payload(client, sub),
        })


class ClientInvoiceMarkPaidView(APIView):
    """
    PATCH /api/v1/clients/<id>/invoices/<invoice_id>/paid/

    Admin marks an invoice as paid (e.g. bank transfer, cash, M-Pesa sent
    outside Paystack). Goes through the same billing.services.apply_invoice_payment
    as Paystack, so the billing date advances and the workspace unlocks.
    Body: { payment_method, payment_reference, amount?, notify? }
      amount  — what was actually received, when it differs from the invoice
                (e.g. a negotiated price); replaces amount_due.
      notify  — email (with paid receipt PDF) + SMS the client. Default true.
    """
    permission_classes = [IsAdminUser]

    def patch(self, request, id, invoice_id):
        from decimal import Decimal, InvalidOperation
        from django.db import transaction
        from billing.services import apply_invoice_payment
        from billing.tasks import send_payment_confirmation

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        try:
            invoice = Invoice.objects.select_related("subscription").get(pk=invoice_id, client=client)
        except Invoice.DoesNotExist:
            return Response({"success": False, "message": "Invoice not found."}, status=404)

        if invoice.is_paid:
            return Response({"success": False, "message": "Invoice is already marked as paid."}, status=400)

        payment_method = request.data.get("payment_method", "Manual")
        payment_reference = request.data.get("payment_reference", "")
        notify = request.data.get("notify", True) not in (False, "false", "0", 0)

        amount = request.data.get("amount")
        if amount not in (None, ""):
            try:
                amount = Decimal(str(amount))
            except InvalidOperation:
                return Response({"success": False, "message": "amount must be a number."}, status=400)
            if amount <= 0:
                return Response({"success": False, "message": "amount must be greater than 0."}, status=400)
        else:
            amount = None
        original_amount = invoice.amount_due

        with transaction.atomic():
            apply_invoice_payment(
                invoice, method=payment_method, reference=payment_reference,
                amount=amount, by=request.user,
            )
            if notify:
                transaction.on_commit(lambda: send_payment_confirmation.delay(invoice.id))

        logger.info(
            "[AdminInvoice] Marked paid: invoice=%s client=%s amount=%s method=%s ref=%s notify=%s by %s",
            invoice.invoice_number, client.account_number, invoice.amount_due,
            payment_method, payment_reference, notify, request.user.email,
        )
        log_admin_action(
            user=request.user, action="update", request=request,
            content_object=client,
            metadata={
                "organization_name": client.organization_name,
                "invoice_number": invoice.invoice_number,
                "payment_method": payment_method,
                "payment_reference": payment_reference,
                "amount": str(invoice.amount_due),
                "original_amount": str(original_amount),
                "notified": notify,
                "field": "invoice_marked_paid",
            },
        )
        sub = invoice.subscription
        return Response({
            "success": True,
            "message": f"Invoice {invoice.invoice_number} marked as paid."
                       + (" Confirmation sent to the client." if notify else ""),
            "data": {
                "invoice_number": invoice.invoice_number,
                "status": invoice.status,
                "amount_due": str(invoice.amount_due),
                "payment_method": invoice.payment_method,
                "payment_reference": invoice.payment_reference,
                "payment_date": invoice.payment_date.isoformat() if invoice.payment_date else None,
                "next_billing_date": sub.next_billing_date.isoformat() if sub else None,
            },
        })


class ClientSubscriptionDiscountView(APIView):
    """
    PUT /api/v1/clients/<id>/subscription/discount/

    The client's agreed monthly price on its current plan (e.g. 4,000 instead
    of 5,000). Body:
      enabled        bool
      monthly_price  "4000.00"   — required when enabling; below the plan price
      ends_on        "2027-03-31" | null — optional; full price returns after it
      note           str         — optional, e.g. "Agreed at signup, 6 months"

    Saving also re-prices the client's open, unpaid renewal invoices on the
    current plan, so the bill, reminders and payment amount all match at once.
    """
    permission_classes = [IsAdminUser]

    def put(self, request, id):
        from decimal import Decimal, InvalidOperation
        from django.db import transaction
        from django.utils.dateparse import parse_date
        from billing.plan_change import renewal_amount

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)
        sub = getattr(client, "subscription", None)
        if sub is None:
            return Response({"success": False, "message": "This client has no subscription yet."}, status=400)

        enabled = request.data.get("enabled")
        if not isinstance(enabled, bool):
            return Response({"success": False, "message": "enabled must be true or false."}, status=400)

        price = sub.discount_monthly_price
        if "monthly_price" in request.data and request.data.get("monthly_price") not in (None, ""):
            try:
                price = Decimal(str(request.data["monthly_price"])).quantize(Decimal("0.01"))
            except (InvalidOperation, TypeError, ValueError):
                return Response({"success": False, "message": "Enter a valid monthly price."}, status=400)
        if enabled:
            if price is None or price <= 0:
                return Response({"success": False, "message": "Enter the agreed monthly price."}, status=400)
            if price >= sub.plan.monthly_price:
                return Response({"success": False,
                                 "message": f"The discounted price must be below {sub.plan.name}'s "
                                            f"{sub.plan.monthly_price:,.0f} a month."}, status=400)

        ends_on = sub.discount_ends_on
        if "ends_on" in request.data:
            raw = request.data.get("ends_on")
            ends_on = parse_date(raw) if raw else None
            if raw and ends_on is None:
                return Response({"success": False, "message": "ends_on must be a date (YYYY-MM-DD)."}, status=400)

        with transaction.atomic():
            sub.discount_enabled = enabled
            sub.discount_monthly_price = price
            sub.discount_plan = sub.plan
            sub.discount_ends_on = ends_on
            if "note" in request.data:
                sub.discount_note = str(request.data.get("note") or "")[:255]
            sub.save(update_fields=["discount_enabled", "discount_monthly_price", "discount_plan",
                                    "discount_ends_on", "discount_note"])

            from billing.sms_billing import set_plan_amount
            repriced = 0
            for invoice in Invoice.objects.filter(subscription=sub, is_paid=False,
                                                  billing_period_months__gt=0, target_plan__isnull=True):
                new_amount = renewal_amount(sub.plan, invoice.billing_period_months, sub)
                previous_amount = invoice.amount_due
                set_plan_amount(invoice, new_amount)  # keeps any SMS on the invoice
                if invoice.amount_due != previous_amount:
                    invoice.save(update_fields=["amount_due", "line_items"])
                    repriced += 1

        log_admin_action(
            user=request.user, action="update", request=request, content_object=client,
            metadata={"organization_name": client.organization_name, "change": "subscription_discount",
                      "enabled": enabled, "monthly_price": str(price) if price is not None else None,
                      "ends_on": ends_on.isoformat() if ends_on else None, "invoices_repriced": repriced},
        )
        logger.info("[AdminSub] Discount %s for %s: %s/month until %s by %s (%d invoice(s) re-priced)",
                    "ON" if enabled else "OFF", client.account_number, price, ends_on, request.user.email, repriced)

        message = (f"Discount on: {sub.monthly_price_for(sub.plan):,.0f} a month." if sub.discount_active
                   else f"Discount off: {sub.plan.monthly_price:,.0f} a month.")
        if repriced:
            message += f" {repriced} open invoice{'s' if repriced != 1 else ''} updated."
        return Response({"success": True, "message": message, "data": _subscription_payload(client, sub)})


# ── Helpers ───────────────────────────────────────────────────────────────────

def _subscription_payload(client, sub):
    return {
        "id": sub.id,
        "plan_id": sub.plan_id,
        "plan_name": sub.plan.name,
        "plan_monthly_price": str(sub.monthly_price_for(sub.plan)),
        "full_monthly_price": str(sub.plan.monthly_price),
        "discount_active": sub.discount_active,
        "billing_cycle": sub.plan.billing_cycle,
        "start_date": sub.start_date.isoformat(),
        "end_date": sub.end_date.isoformat(),
        "next_billing_date": sub.next_billing_date.isoformat(),
        "subscription_status": sub.subscription_status,
        "is_trial": sub.is_trial,
        "is_cancelled": sub.is_cancelled,
        "trial_ends_at": client.trial_ends_at.isoformat() if client.trial_ends_at else None,
    }
