import logging
import requests
from django.conf import settings

logger = logging.getLogger('billing')


def overdue_payment_context(client):
    """
    Context for the two overdue messages (payment_due_today and
    payment_final_reminder): who, how much, which invoice, and the last day
    they can pay before the grace period ends and the workspace is paused.
    """
    from datetime import timedelta
    from django.utils import timezone
    from invoicing.models import Invoice

    sub = getattr(client, "subscription", None)
    invoice = (
        Invoice.objects.filter(client=client, is_paid=False)
        .exclude(billing_period_months=0, target_plan__isnull=True)  # SMS bill / fee: not what's overdue
        .order_by("-due_date").first()
        if sub is not None else None
    )
    if invoice is not None:
        amount = invoice.amount_due
    elif sub is not None:
        amount = sub.cycle_amount(sub.plan)
    else:
        amount = None

    # grace_period_ends_at is the moment the pause kicks in (just after
    # midnight) — the last full day to pay is the day before.
    grace_end = client.grace_period_ends_at
    pay_by = (timezone.localtime(grace_end).date() - timedelta(days=1)) if grace_end else None

    from billing.mpesa import paybill_for

    return {
        "first_name": client.first_name or "there",
        "organization_name": client.organization_name,
        "account_number": client.account_number or "—",
        "paybill_number": paybill_for(client),
        "amount_due": f"{amount:,.2f}" if amount is not None else "—",
        "currency": (invoice.currency if invoice else "") or "KES",
        "invoice_number": invoice.invoice_number if invoice else "—",
        "pay_by": pay_by.strftime("%d %b %Y") if pay_by else "—",
    }


class PlatformPaystackService:
    """
    Paystack card + mobile money payments using Lendpoint's own platform
    account. The sole payment rail for platform subscription billing —
    covers card, M-Pesa, and every other channel Paystack supports in Kenya.

    Required settings (loaded from env):
        PAYSTACK_SECRET_KEY
        PAYSTACK_PUBLIC_KEY   (used by the frontend, not this service)
        PAYSTACK_BASE_URL     (defaults to https://api.paystack.co)
    """

    def __init__(self):
        self.secret_key = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
        self.base_url = getattr(settings, 'PAYSTACK_BASE_URL', 'https://api.paystack.co').rstrip('/')

    def _check_configured(self):
        if not self.secret_key:
            raise RuntimeError(
                "Paystack credentials not configured. Set PAYSTACK_SECRET_KEY in your environment."
            )

    def _headers(self):
        return {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    def initialize_transaction(self, email, amount, reference, callback_url, currency="KES", metadata=None):
        self._check_configured()

        payload = {
            "email": email,
            # Paystack amounts are in the lowest currency unit (e.g. cents).
            "amount": int(round(float(amount) * 100)),
            "currency": currency,
            "reference": reference,
            "callback_url": callback_url,
        }
        if metadata:
            payload["metadata"] = metadata

        logger.info(
            "[PlatformPaystack] Initialize → email=%s amount=%s reference=%s",
            email, amount, reference,
        )
        response = requests.post(
            f"{self.base_url}/transaction/initialize",
            json=payload, headers=self._headers(), timeout=30,
        )
        response.raise_for_status()
        return response.json()

    def verify_transaction(self, reference):
        self._check_configured()

        response = requests.get(
            f"{self.base_url}/transaction/verify/{reference}",
            headers=self._headers(), timeout=30,
        )
        response.raise_for_status()
        return response.json()


def apply_invoice_payment(invoice, *, method, reference, amount=None, by=None):
    """
    Mark `invoice` paid and bring the subscription/workspace in line — the
    one place both Paystack (billing.tasks.process_paystack_event) and an
    admin's manual reconciliation (ClientInvoiceMarkPaidView) go through, so
    they can't drift. `amount`, when given, records what was actually
    received (e.g. a negotiated price) in place of the invoiced amount.

    Call inside transaction.atomic().
    """
    from datetime import timedelta
    from dateutil.relativedelta import relativedelta
    from django.utils import timezone
    from clients.tasks.flag_overdue_subscriptions import GRACE_DAYS
    from invoicing.models import Invoice
    from billing.plan_change import switch_plan

    if amount is not None:
        invoice.amount_due = amount
    invoice.is_paid = True
    # Paid in full: any part payments recorded so far now total the invoice.
    invoice.amount_paid = max(invoice.amount_paid or 0, invoice.amount_due)
    invoice.payment_method = method
    invoice.payment_reference = reference
    invoice.save()

    client = invoice.client
    subscription = invoice.subscription
    if subscription is not None:
        # This payment covers the period — any other unpaid invoice for the
        # subscription (one generate_upcoming_invoices auto-opened, or a stray
        # duplicate) is superseded; delete it so it stops showing as a phantom
        # "Upcoming Payment" on the Billing page even though the tenant is paid up.
        # Not superseded: one-off charges (no months, no plan change — e.g. a
        # migration/onboarding fee billed on its own) and invoices already
        # part-paid. A one-off charge being paid supersedes nothing.
        one_off = invoice.billing_period_months == 0 and invoice.target_plan_id is None
        if not one_off:
            (Invoice.objects.filter(subscription=subscription, is_paid=False).exclude(pk=invoice.pk)
             .exclude(amount_paid__gt=0).exclude(billing_period_months=0, target_plan__isnull=True)
             .delete())

        today = timezone.localdate()
        months = invoice.billing_period_months if invoice.billing_period_months is not None else 1
        target = invoice.target_plan
        if months == 0:
            if one_off:
                # An SMS bill or a fee: it doesn't pay for the subscription, so
                # it mustn't lift a suspension or clear the overdue deadline.
                return invoice
            # A prorated upgrade: it tops up the period already paid for, so
            # the dates stay put — only the plan changes.
            if target is not None and target.pk != subscription.plan_id:
                switch_plan(subscription, target)
            if client.status == client.Status.SUSPENDED or not client.is_active:
                client.reactivate(by=by)
            client.clear_lifecycle_deadlines()
            return invoice

        due = subscription.next_billing_date
        # Keep the billing date fixed: paying early stacks on top of the
        # current period, and paying late within the grace period still
        # covers from the original due date (6 Oct → 6 Nov, not 9 Oct →
        # 9 Nov). Only a tenant that lapsed past grace — workspace locked,
        # so no service used — starts a fresh cycle from today. Trials
        # get no grace (they lock at trial end), so an expired trial
        # converting also starts from today.
        if due is None:
            base_date = today
        elif subscription.is_trial:
            base_date = max(due, today)
        elif due + timedelta(days=GRACE_DAYS) >= today:
            base_date = due
        else:
            base_date = today
        subscription.next_billing_date = base_date + relativedelta(months=months)
        subscription.end_date = subscription.next_billing_date
        subscription.is_trial = False
        subscription.is_cancelled = False
        subscription.subscription_status = "active"
        subscription.save()

        # The plan this payment is for (a change from the Billing page, or a
        # renewal after a scheduled downgrade). A cheaper plan paid ahead,
        # while the current plan still has paid time, waits for that time to
        # run out (billing.tasks.apply_scheduled_plan_changes); anything else
        # switches now.
        if target is not None and target.pk != subscription.plan_id:
            if base_date > today and target.monthly_price < subscription.plan.monthly_price:
                subscription.pending_plan = target
                subscription.pending_plan_date = base_date
                subscription.save(update_fields=["pending_plan", "pending_plan_date"])
            else:
                switch_plan(subscription, target)

    if client.status == client.Status.SUSPENDED or not client.is_active:
        client.reactivate(by=by)
    client.clear_lifecycle_deadlines()
    return invoice
