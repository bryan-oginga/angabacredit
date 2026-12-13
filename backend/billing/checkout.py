"""
Opening the invoice a tenant is about to pay — shared by Paystack (non-Kenyan
lenders) and M-Pesa (Kenyan lenders), so both bill exactly the same amount
for the same choice. Nothing here moves money or changes the subscription;
that only happens once payment is confirmed (billing.services.apply_invoice_payment).
"""
from datetime import timedelta

from django.utils import timezone

from billing.sms_billing import attach_sms
from invoicing.models import Invoice
from subscriptions.models.client_subscription import ClientSubscription

MAX_BILLING_MONTHS = 24


class CheckoutError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def clamp_months(raw, default=1):
    try:
        months = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(months, MAX_BILLING_MONTHS))


def subscribe_invoice(client, plan, billing_cycle="monthly", months=1):
    """
    The lockout screen's "choose a plan and pay": an invoice for `plan`. The
    plan goes on the invoice (target_plan) and only becomes the subscription's
    plan once paid — an abandoned checkout changes nothing.
    """
    if billing_cycle not in ("monthly", "yearly"):
        raise CheckoutError("billing_cycle must be 'monthly' or 'yearly'.")
    # Paying several months upfront only makes sense against the monthly price.
    months = clamp_months(months) if billing_cycle == "monthly" else 1

    existing = ClientSubscription.objects.filter(client=client).first()
    if existing is not None:
        unit = existing.yearly_price_for(plan) if billing_cycle == "yearly" else existing.monthly_price_for(plan)
    else:
        from billing.mpesa import billing_currency
        unit = plan.price_in(billing_currency(client), billing_cycle)
    amount = unit * months
    start_date = timezone.now().date()

    sub, created = ClientSubscription.objects.get_or_create(
        client=client,
        defaults={"plan": plan, "start_date": start_date, "end_date": start_date, "next_billing_date": start_date},
    )
    if created:
        # end_date/next_billing_date are non-nullable; the real period is set on payment.
        duration_days = 365 if billing_cycle == "yearly" else 30 * months
        sub.end_date = start_date + timedelta(days=duration_days)
        sub.next_billing_date = sub.end_date
        sub.save(update_fields=["end_date", "next_billing_date"])

    cycle_label = "yearly" if billing_cycle == "yearly" else (f"{months} month(s)" if months > 1 else "monthly")
    return attach_sms(Invoice.objects.create(
        client=client,
        subscription=sub,
        amount_due=amount,
        invoice_type="Regular",
        invoice_description=f"{plan.name} ({cycle_label})",
        billing_period_months=months,
        target_plan=plan if plan.pk != sub.plan_id else None,
    ))


def renewal_invoice(client, months=1, invoice_id=None):
    """
    Pay ahead on the current plan for `months`. Reuses the named unpaid
    invoice, or else the latest open renewal invoice (e.g. the one
    generate_upcoming_invoices opened), so paying never leaves a stale
    1-month invoice unpaid beside a new one.
    """
    from billing.plan_change import renewal_amount

    sub = ClientSubscription.objects.select_related("plan", "pending_plan").filter(client=client).first()
    if sub is None:
        raise CheckoutError("No subscription to renew — choose a plan first.", status=404)

    months = clamp_months(months)

    if invoice_id:
        invoice = Invoice.objects.filter(pk=invoice_id, client=client, is_paid=False).first()
        if invoice is None:
            raise CheckoutError("Invoice not found or already paid.", status=404)
        if invoice.billing_period_months == 0 and invoice.target_plan_id:
            # A prorated upgrade is a one-off charge — paid as it is.
            return invoice
    else:
        invoice = (
            Invoice.objects.filter(client=client, subscription=sub, is_paid=False)
            .exclude(billing_period_months=0)  # upgrades and one-off charges aren't renewals
            .order_by("-created_at").first()
        )
    if invoice is not None:
        align_invoice_currency(invoice)
    if invoice is not None and (invoice.line_items or (invoice.amount_paid or 0) > 0):
        # An itemised invoice (plan + SMS, onboarding fee…) or one already
        # part-paid is paid as issued — re-pricing it to the plan would drop
        # the other lines or the money already received.
        return invoice

    # Renewals bill the plan the next period is on (after a scheduled downgrade,
    # the new plan). An invoice for a chosen plan (a trial choosing Professional)
    # keeps that plan — re-pricing it at the trial plan would bill nothing.
    target = invoice.target_plan if invoice is not None and invoice.target_plan_id else sub.pending_plan
    plan = target or sub.renewal_plan
    amount = renewal_amount(plan, months, sub)
    if amount <= 0:
        raise CheckoutError("Choose a plan to pay for first.")
    description = f"{plan.name} — {months} month(s)" if target else f"{plan.name} — {months} month(s) renewal"

    if invoice is None:
        return attach_sms(Invoice.objects.create(
            client=client, subscription=sub, amount_due=amount, invoice_type="Regular",
            invoice_description=description, billing_period_months=months, target_plan=target,
        ))
    invoice.amount_due = amount
    invoice.currency = sub.currency
    invoice.billing_period_months = months
    invoice.invoice_description = description
    invoice.target_plan = target
    invoice.save(update_fields=["amount_due", "currency", "billing_period_months", "invoice_description", "target_plan"])
    return attach_sms(invoice)


def invoice_json(invoice):
    return {
        "id": invoice.pk,
        "invoice_number": invoice.invoice_number,
        "amount_due": str(invoice.amount_due),
        "currency": invoice.currency or "KES",
        "description": invoice.invoice_description,
        "billing_period_months": invoice.billing_period_months,
        "is_paid": invoice.is_paid,
        "amount_paid": str(invoice.amount_paid),
        "balance_due": str(invoice.balance_due),
    }


def align_invoice_currency(invoice):
    """
    An unpaid invoice raised before the workspace changed country (KES, while
    it now pays in USD, or the reverse) is re-priced in what it pays in now,
    so it can be paid at all. A part-paid or itemised invoice (plan + SMS,
    fees) is left as issued: money or other charges are already in its
    currency. Returns the invoice.
    """
    from billing.mpesa import KES_PER_USD, billing_currency, kes_to_usd
    from billing.plan_change import renewal_amount

    if invoice.is_paid or (invoice.amount_paid or 0) > 0 or invoice.line_items:
        return invoice
    want = billing_currency(invoice.client)
    if (invoice.currency or "KES") == want:
        return invoice

    sub = invoice.subscription
    sub.__dict__.pop("_currency", None)
    months = invoice.billing_period_months
    if months:
        plan = invoice.target_plan or sub.renewal_plan
        amount = renewal_amount(plan, months, sub)
    elif want == "USD":
        amount = kes_to_usd(invoice.amount_due)
    else:
        amount = invoice.amount_due * KES_PER_USD
    invoice.amount_due = amount
    invoice.currency = want
    invoice.save(update_fields=["amount_due", "currency", "updated_at"])
    return invoice
