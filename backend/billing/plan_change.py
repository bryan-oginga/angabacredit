"""
Self-service plan changes from the tenant's Billing page.

    quote_plan_change(sub, plan)   -> what a change would cost and when it lands
    switch_plan(sub, plan)         -> move the subscription onto `plan` now

How each change is handled (quote "kind"):

  trial      Still in the free trial: pay for the chosen plan for the chosen
             months. The paid period starts when the trial ends (no trial
             days lost); choosing a cheaper plan than the one being trialled
             keeps the trial's features until the trial ends.
  upgrade    Paid up, to a dearer plan: pay the price difference for the days
             left in the period already paid for; the plan switches once
             Paystack confirms (Invoice.target_plan, billing_period_months=0
             so the billing date doesn't move).
  downgrade  Paid up, to a cheaper plan: no charge, no refund — the current
             plan runs to the end of the paid period, then switches
             (ClientSubscription.pending_plan / pending_plan_date).
  renew      Trial over, or the paid period has run out: pay the new plan for
             the chosen months; the plan switches on payment.
"""
import logging
from decimal import ROUND_CEILING, Decimal

from django.utils import timezone

logger = logging.getLogger('billing')

# Plans a tenant can pick themselves. Enterprise is sold on custom pricing
# (seed_plans.py) and Trial isn't something you change *to*.
SELF_SERVE_PLAN_NAMES = ("Starter", "Professional")
DAYS_PER_MONTH = 30


class PlanChangeError(Exception):
    pass


def self_serve_plans():
    from subscriptions.models.subscription_plans import SubscriptionPlan
    plans = SubscriptionPlan.objects.filter(name__in=SELF_SERVE_PLAN_NAMES, is_active=True)
    return sorted(plans, key=lambda p: p.monthly_price)


def is_paid_up(sub, today=None):
    """A paid (non-trial) subscription whose period hasn't run out yet."""
    today = today or timezone.localdate()
    return (
        not sub.is_trial
        and not sub.is_cancelled
        and sub.next_billing_date is not None
        and sub.next_billing_date > today
    )


def renewal_amount(plan, months, sub=None):
    """What `months` of `plan` cost — whole years of a yearly plan at the yearly
    price. With `sub`, the client's agreed discount applies (ClientSubscription
    .monthly_price_for / yearly_price_for)."""
    monthly = sub.monthly_price_for(plan) if sub is not None else plan.monthly_price
    yearly = sub.yearly_price_for(plan) if sub is not None else plan.yearly_price  # KES without a subscription
    if plan.billing_cycle == "yearly" and months % 12 == 0:
        return yearly * (months // 12)
    return monthly * months


def quote_plan_change(sub, plan, months=1, today=None):
    today = today or timezone.localdate()
    if plan.name not in SELF_SERVE_PLAN_NAMES or not plan.is_active:
        raise PlanChangeError(f"{plan.name} can't be chosen here — please contact us to move to it.")
    in_trial = sub.is_trial and sub.next_billing_date and sub.next_billing_date >= today
    if plan.pk == sub.plan_id and not sub.pending_plan_id and not in_trial:
        raise PlanChangeError(f"You're already on {plan.name}.")

    quote = {
        "plan_id": plan.pk,
        "plan_name": plan.name,
        "monthly_price": sub.monthly_price_for(plan),
        "current_plan": sub.plan.name,
        "months": 1,
        "days_left": 0,
        "amount": Decimal("0"),
        "effective_date": today,
        "requires_payment": False,
    }

    if plan.pk == sub.plan_id and not in_trial:
        # Back to the current plan while a downgrade is scheduled — just cancel it.
        quote["kind"] = "cancel_downgrade"
        quote["message"] = f"Your scheduled change to {sub.pending_plan.name} will be cancelled — you stay on {plan.name}."
        return quote

    if in_trial:
        amount = renewal_amount(plan, months, sub)
        quote.update(kind="trial", months=months, amount=amount, requires_payment=True,
                     effective_date=sub.next_billing_date)
        quote["message"] = (
            f"Pay for {months} month(s) of {plan.name}. Your paid period starts when your free trial "
            f"ends on {sub.next_billing_date:%d %b %Y}, so you don't lose any trial days."
        )
        return quote

    if not is_paid_up(sub, today):
        amount = renewal_amount(plan, months, sub)
        quote.update(kind="renew", months=months, amount=amount, requires_payment=True)
        quote["message"] = f"Pay for {months} month(s) of {plan.name}; you'll switch as soon as payment is confirmed."
        return quote

    days_left = (sub.next_billing_date - today).days
    quote["days_left"] = days_left
    # Up or down is decided on list prices; the top-up for the days left is
    # measured from what the client actually pays now (an agreed discount
    # included — the new plan is charged at its full price).
    new_price = plan.price_in(sub.currency, "monthly")
    difference = new_price - sub.monthly_price_for(sub.plan)

    if plan.monthly_price < sub.plan.monthly_price:
        quote.update(kind="downgrade", effective_date=sub.next_billing_date)
        quote["message"] = (
            f"You keep {sub.plan.name} until {sub.next_billing_date:%d %b %Y} (already paid for), "
            f"then move to {plan.name} at {sub.currency} {new_price:,.0f} a month. No charge today."
        )
        return quote

    amount = (max(difference, Decimal("0")) * days_left / DAYS_PER_MONTH).quantize(Decimal("1"), rounding=ROUND_CEILING)
    quote.update(kind="upgrade", amount=amount, requires_payment=amount > 0)
    quote["message"] = (
        f"You pay the difference for the {days_left} day(s) left in your current period; "
        f"you switch to {plan.name} as soon as payment is confirmed. "
        f"Your billing date stays {sub.next_billing_date:%d %b %Y}, then {plan.name} is "
        f"{sub.currency} {new_price:,.0f} a month."
    )
    return quote


def switch_plan(sub, plan):
    """
    Move the subscription onto `plan` now and give the workspace that plan's
    features (Main Branch, books — see apply_plan_change). Clears any
    scheduled change. Returns apply_plan_change's notes.

    A failure applying features is logged, not raised: this runs inside a
    payment, and the money must still be recorded. `manage.py change_plan`
    re-applies the features.
    """
    from django.db import transaction
    from subscriptions.preset_service import apply_plan_change
    from subscriptions.presets import slug_for_plan_name

    old = sub.plan.name
    sub.plan = plan
    sub.pending_plan = None
    sub.pending_plan_date = None
    sub.save(update_fields=["plan", "pending_plan", "pending_plan_date"])

    slug = slug_for_plan_name(plan.name)
    if not slug:
        return []
    try:
        with transaction.atomic():
            notes = apply_plan_change(sub.client, slug)
    except Exception:
        logger.exception(
            "[PlanChange] %s moved %s -> %s but applying features failed — run change_plan",
            sub.client.schema_name, old, plan.name,
        )
        return []
    logger.info("[PlanChange] %s: %s -> %s (%s)", sub.client.schema_name, old, plan.name, "; ".join(notes))
    return notes


def schedule_downgrade(sub, plan):
    """
    Switch to `plan` when the paid period ends. Open renewal invoices are
    re-priced on the new plan so the next payment is the cheaper amount.
    """
    from invoicing.models import Invoice

    from billing.sms_billing import set_plan_amount

    sub.pending_plan = plan
    sub.pending_plan_date = sub.next_billing_date
    sub.save(update_fields=["pending_plan", "pending_plan_date"])
    for invoice in Invoice.objects.filter(subscription=sub, is_paid=False, billing_period_months__gt=0):
        months = invoice.billing_period_months
        invoice.target_plan = plan
        invoice.invoice_description = f"{plan.name} — {months} month(s) renewal"
        set_plan_amount(invoice, renewal_amount(plan, months, sub))
        invoice.save(update_fields=["amount_due", "line_items", "target_plan", "invoice_description"])


def cancel_scheduled_change(sub):
    from billing.sms_billing import set_plan_amount
    from invoicing.models import Invoice

    sub.pending_plan = None
    sub.pending_plan_date = None
    sub.save(update_fields=["pending_plan", "pending_plan_date"])
    for invoice in Invoice.objects.filter(subscription=sub, is_paid=False, billing_period_months__gt=0):
        months = invoice.billing_period_months
        invoice.target_plan = None
        invoice.invoice_description = f"{sub.plan.name} — {months} month(s) renewal"
        set_plan_amount(invoice, renewal_amount(sub.plan, months, sub))
        invoice.save(update_fields=["amount_due", "line_items", "target_plan", "invoice_description"])


def open_plan_change_invoice(sub, quote):
    """
    The invoice for a paid change (upgrade or renew). An open invoice is
    reused rather than adding another — like BillingRenewPaystackView — so an
    abandoned checkout doesn't leave a second unpaid invoice behind:
      upgrade  reuses an earlier unpaid upgrade invoice;
      renew    reuses any open invoice (the old plan's renewal it replaces).
    """
    from invoicing.models import Invoice
    from subscriptions.models.subscription_plans import SubscriptionPlan

    from billing.sms_billing import attach_sms, set_plan_amount

    plan = SubscriptionPlan.objects.get(pk=quote["plan_id"])
    open_invoices = Invoice.objects.filter(subscription=sub, is_paid=False).order_by("-created_at")
    if quote["kind"] == "upgrade":
        months = 0  # tops up the current period; the billing date doesn't move
        description = f"Upgrade to {plan.name} — {quote['days_left']} day(s) prorated"
        invoice = open_invoices.filter(billing_period_months=0, target_plan__isnull=False).first()
    else:  # trial or renew: pays for whole months of the plan
        months = quote["months"]
        description = f"{plan.name} — {months} month(s)"
        # Not a one-off charge (SMS, onboarding fee): that stays owed as it is.
        invoice = open_invoices.exclude(billing_period_months=0, target_plan__isnull=True).first()

    if invoice is None:
        invoice = Invoice.objects.create(
            client=sub.client,
            subscription=sub,
            amount_due=quote["amount"],
            invoice_type="Regular",
            invoice_description=description,
            billing_period_months=months,
            target_plan=plan,
            due_date=timezone.localdate(),
        )
        return attach_sms(invoice) if months else invoice
    invoice.invoice_description = description
    set_plan_amount(invoice, quote["amount"])
    invoice.billing_period_months = months
    invoice.target_plan = plan
    invoice.due_date = timezone.localdate()
    invoice.save()
    return attach_sms(invoice) if months else invoice


STALE_UPGRADE_INVOICE_DAYS = 3


def drop_stale_upgrade_invoices(today=None):
    """
    An upgrade checkout the tenant walked away from leaves an unpaid upgrade
    invoice on their Billing page; drop it after a few days. (Overdue status
    runs off next_billing_date, not invoices, so it never locked anyone out.)
    """
    from datetime import timedelta
    from invoicing.models import Invoice

    today = today or timezone.localdate()
    stale = Invoice.objects.filter(
        is_paid=False,
        billing_period_months=0,
        target_plan__isnull=False,
        issue_date__lt=today - timedelta(days=STALE_UPGRADE_INVOICE_DAYS),
    ).exclude(paystack_transactions__status="COMPLETED")
    return stale.delete()[0]


def apply_scheduled_plan_changes(today=None):
    """Daily: carry out downgrades whose paid period has ended."""
    from subscriptions.models.client_subscription import ClientSubscription

    today = today or timezone.localdate()
    due = ClientSubscription.objects.select_related("client", "plan", "pending_plan").filter(
        pending_plan__isnull=False, pending_plan_date__lte=today,
    )
    count = 0
    for sub in due:
        try:
            switch_plan(sub, sub.pending_plan)
            count += 1
        except Exception:
            logger.exception("[PlanChange] Scheduled change failed for %s", sub.client.schema_name)
    return count
