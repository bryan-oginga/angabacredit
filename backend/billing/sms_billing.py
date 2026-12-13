"""
Billing clients for SMS sent on LendPoint's own SMS account.

clients.PlatformSMSUsage counts every unit a client sends on our account,
codes and passwords included. For paying Kenyan clients those units are
charged on the next invoice: when a renewal invoice is opened, attach_sms()
adds everything not yet billed. Clients paid up for months ahead get an
SMS-only invoice on the 1st (billing.tasks.bill_sms_for_prepaid_clients).

Not billed: trial SMS, SMS on a client's own gateway, and clients billed in
USD (SMS costs differ by country).
"""
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

MIN_SMS_INVOICE = Decimal("50")   # a smaller SMS-only bill waits for next month


def rate_for(client):
    if client.sms_rate is not None:
        return client.sms_rate
    return Decimal(str(getattr(settings, "PLATFORM_SMS_RATE", "0.70")))


def is_billable(client):
    from billing.mpesa import billing_currency
    from clients.services.platform_sms import is_trial
    return not is_trial(client) and billing_currency(client) == "KES"


def unbilled(client):
    """[(period, units)] sent but not on any invoice yet, oldest first."""
    from billing.models import SMSCharge
    from clients.models import PlatformSMSUsage

    charged = dict(SMSCharge.objects.filter(client=client).order_by().values("period")
                   .annotate(n=Sum("units")).values_list("period", "n"))
    rows = []
    for u in PlatformSMSUsage.objects.filter(client=client).exclude(period="trial").order_by("period"):
        units = u.units - u.free_units - charged.get(u.period, 0)
        if units > 0:
            rows.append((u.period, units))
    return rows


def _cost(units, rate):
    return (rate * units).quantize(Decimal("0.01"))


def summary(client):
    """For the Billing page and the admin portal."""
    billed = is_billable(client)
    units = sum(n for _, n in unbilled(client)) if billed else 0
    rate = rate_for(client)
    return {"billed": billed, "rate": str(rate), "unbilled_units": units,
            "unbilled_amount": str(_cost(units, rate))}


def usage(client, months=6):
    """What the client sees on their Billing page: SMS sent and cost, newest month first."""
    from billing.models import SMSCharge
    from clients.models import PlatformSMSUsage
    from clients.services.platform_sms import allowance_for

    a = allowance_for(client)
    billed, rate = is_billable(client), rate_for(client)
    open_units = dict(unbilled(client)) if billed else {}
    charges = {}
    for c in SMSCharge.objects.filter(client=client).select_related("invoice"):
        charges.setdefault(c.period, []).append(c)
    sent = dict(PlatformSMSUsage.objects.filter(client=client).values_list("period", "units"))
    sent.pop("trial", None)
    if not a.trial:
        sent.setdefault(a.period, 0)
    history = []
    for period in sorted(sent, reverse=True)[:months]:
        rows = charges.get(period, [])
        history.append({
            "period": period, "sent": sent[period],
            "cost": str(sum((c.amount for c in rows), Decimal("0")) + _cost(open_units.get(period, 0), rate)),
            "unbilled_units": open_units.get(period, 0),
            "invoices": [{"id": i.pk, "number": i.invoice_number, "paid": i.is_paid}
                         for i in {c.invoice_id: c.invoice for c in rows}.values()],
        })
    return {"trial": a.trial, "period": a.period, "used": a.used, "limit": a.limit, "history": history}


def _sms_total(invoice):
    return invoice.sms_charges.aggregate(s=Sum("amount"))["s"] or Decimal("0")


def _sms_lines(invoice):
    return [{"kind": "sms", "description": f"SMS, {datetime.strptime(c.period, '%Y-%m'):%B %Y}",
             "detail": f"{c.units:,} SMS × KES {c.rate:.2f}", "amount": str(c.amount)}
            for c in invoice.sms_charges.order_by("period", "id")]


def _is_custom(invoice):
    """Itemised by hand (onboarding fee, discount…) rather than by this module."""
    return any(li.get("kind") not in ("plan", "sms") for li in invoice.line_items or [])


def set_plan_amount(invoice, plan_amount):
    """
    Re-price an open invoice's plan, keeping any SMS on it. Sets amount_due
    and line_items; the caller saves both.
    """
    sms = _sms_lines(invoice)
    invoice.amount_due = plan_amount + _sms_total(invoice)
    if sms:
        invoice.line_items = [{"kind": "plan", "description": invoice.invoice_description or "Subscription",
                               "amount": str(plan_amount)}] + sms
    elif not _is_custom(invoice):
        invoice.line_items = []


@transaction.atomic
def attach_sms(invoice):
    """Put the client's unbilled SMS on an open, unpaid invoice. Returns the invoice."""
    from billing.models import SMSCharge
    from clients.models import Client
    from invoicing.models import Invoice

    if (invoice.is_paid or (invoice.amount_paid or 0) > 0 or (invoice.currency or "KES") != "KES"
            or not is_billable(invoice.client)):
        return invoice
    # One biller at a time per client, so the same SMS can't go on two invoices.
    # (no_key: rows referring to the client can still be inserted meanwhile.)
    client = Client.objects.select_for_update(no_key=True).get(pk=invoice.client_id)

    # Another unpaid renewal invoice (an abandoned checkout) is superseded when
    # this one is paid: move its SMS here, or they'd be missed this time round.
    if invoice.billing_period_months:
        held = SMSCharge.objects.filter(
            client=client, invoice__is_paid=False, invoice__amount_paid=0, invoice__billing_period_months__gt=0,
        ).exclude(invoice=invoice).values_list("invoice_id", flat=True)
        for other in Invoice.objects.filter(pk__in=set(held)):
            other.amount_due -= _sms_total(other)
            other.sms_charges.all().delete()
            items = [li for li in other.line_items if li.get("kind") != "sms"]
            other.line_items = items if any(li.get("kind") != "plan" for li in items) else []
            other.save(update_fields=["amount_due", "line_items", "updated_at"])

    rate = rate_for(client)
    rows = unbilled(client)
    if not rows or rate <= 0:
        return invoice
    base = [li for li in invoice.line_items or [] if li.get("kind") != "sms"]
    if not base and invoice.amount_due > 0:
        base = [{"kind": "plan", "description": invoice.invoice_description or "Subscription",
                 "amount": str(invoice.amount_due)}]
    for period, units in rows:
        charge = SMSCharge.objects.create(client=client, invoice=invoice, period=period, units=units,
                                          rate=rate, amount=_cost(units, rate))
        invoice.amount_due += charge.amount
    invoice.line_items = base + _sms_lines(invoice)
    invoice.save(update_fields=["amount_due", "line_items", "updated_at"])
    return invoice


@transaction.atomic
def sms_only_invoice(sub):
    """A one-off invoice for just the SMS, or None when there's too little to bill."""
    from invoicing.models import Invoice

    client = sub.client
    if not is_billable(client):
        return None
    if _cost(sum(n for _, n in unbilled(client)), rate_for(client)) < MIN_SMS_INVOICE:
        return None
    invoice = attach_sms(Invoice.objects.create(
        client=client, subscription=sub, amount_due=Decimal("0"), invoice_type="Regular",
        invoice_description="SMS usage", billing_period_months=0,
        due_date=timezone.localdate() + timedelta(days=7),
    ))
    if not invoice.amount_due:   # billed elsewhere meanwhile
        invoice.delete()
        return None
    return invoice
