"""
M-Pesa for LendPoint's own subscription billing, on the platform paybill.

Kenyan lenders pay with M-Pesa (Paystack's fees are too high to route them
through it); Paystack is only offered to lenders outside Kenya. A Kenyan lender
pays an invoice either way:

  * STK prompt — PlatformMpesaService.stk_push(); Safaricom calls
    /integrations/billing-mpesa/stk-callback/ with the result.
  * Paybill — they pay the paybill themselves with their LendPoint account
    number (ACC123X). The paybill is shared with Brilio's bulk portal, which
    owns the paybill's C2B confirmation URL; it forwards confirmations for
    LendPoint account numbers to /integrations/billing-mpesa/c2b/, signed
    with PLATFORM_C2B_FORWARD_SECRET.

Both land in settle_mpesa_payment(), which applies the money through
billing.services.apply_invoice_payment — the same path Paystack and an
admin's manual mark-paid use.
"""
import base64
import logging
import re
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

logger = logging.getLogger("billing")

PLATFORM_PAYBILL_DEFAULT = "1527697"
# Pennies and rounding: STK amounts are whole shillings.
AMOUNT_TOLERANCE = Decimal("1.00")
ACCOUNT_REF_RE = re.compile(r"^\s*ACC\s*-?\s*(\d{3})\s*([A-Z])\s*$", re.I)


def paybill_number():
    return getattr(settings, "PLATFORM_MPESA_SHORTCODE", "") or PLATFORM_PAYBILL_DEFAULT


def normalize_account_ref(ref):
    """'acc 281q' / 'ACC-281Q' → 'ACC281Q'; None when it isn't a LendPoint account number."""
    match = ACCOUNT_REF_RE.match(ref or "")
    return f"ACC{match.group(1)}{match.group(2).upper()}" if match else None


def pays_with_mpesa(client=None):
    """
    Whether the current tenant pays with M-Pesa (a Kenyan lender) rather than
    Paystack. Read from the tenant's own localization settings (currency KES,
    the default), so call it inside the tenant's schema — any API request is.
    """
    try:
        from settings.models.localization_settings import LocalizationSettings
        loc = LocalizationSettings.objects.only("currency_code").first()
    except Exception:
        loc = None
    if loc is not None:
        return (loc.currency_code or "KES").upper() == "KES"
    phone = (getattr(client, "phone_number", "") or "").replace("+", "")
    return not phone or phone.startswith(("254", "07", "01"))


# Fallback KES → USD rate for plans with no USD price set (KES 5,000 ≈ USD 39).
KES_PER_USD = 129


def kes_to_usd(amount):
    from decimal import Decimal, ROUND_HALF_UP
    return (Decimal(amount or 0) / KES_PER_USD).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def billing_currency(client):
    """
    "KES" for Kenyan lenders (pay by M-Pesa), "USD" for lenders elsewhere
    (Paystack). Safe from any schema: it looks inside the client's own.
    """
    from django_tenants.utils import schema_context
    try:
        with schema_context(client.schema_name):
            return "KES" if pays_with_mpesa(client) else "USD"
    except Exception:
        return "KES" if pays_with_mpesa(client) else "USD"


def paybill_for(client):
    """The paybill to print in a client's billing emails — "" for lenders outside Kenya.
    Safe to call from the public schema (Celery): it looks inside the client's own."""
    from django_tenants.utils import schema_context
    try:
        with schema_context(client.schema_name):
            return paybill_number() if pays_with_mpesa(client) else ""
    except Exception:
        return paybill_number()


def payment_options(client):
    """What the Billing page offers this tenant."""
    from billing.fx import display_options
    currency = billing_currency(client)
    mpesa = currency == "KES"
    return {
        # USD lenders see amounts in their own currency (billing.fx); charged in USD.
        **display_options(client, currency),
        "method": "mpesa" if mpesa else "paystack",
        "currency": "KES" if mpesa else "USD",
        "paybill": paybill_number() if mpesa else None,
        "account_number": client.account_number,
        "stk_enabled": mpesa and PlatformMpesaService().is_configured(),
        "phone_number": client.phone_number or "",  # default number for the prompt
    }


class PlatformMpesaService:
    """Daraja STK push on the platform paybill (PLATFORM_MPESA_* settings)."""

    def __init__(self):
        self.consumer_key = getattr(settings, "PLATFORM_MPESA_CONSUMER_KEY", "")
        self.consumer_secret = getattr(settings, "PLATFORM_MPESA_CONSUMER_SECRET", "")
        self.passkey = getattr(settings, "PLATFORM_MPESA_PASSKEY", "")
        self.shortcode = paybill_number()
        self.base_url = getattr(settings, "PLATFORM_MPESA_BASE_URL", "https://api.safaricom.co.ke").rstrip("/")

    def is_configured(self):
        return bool(self.consumer_key and self.consumer_secret and self.passkey)

    @property
    def callback_url(self):
        # Same host as the tenants' M-Pesa callbacks (integrations.models.mpesa_config):
        # /integrations/ is only served on api.lendpoint.africa — SITE_URL redirects.
        domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
        return f"https://{domain}/integrations/billing-mpesa/stk-callback/"

    def _token(self):
        creds = base64.b64encode(f"{self.consumer_key}:{self.consumer_secret}".encode()).decode()
        response = requests.get(
            f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials",
            headers={"Authorization": f"Basic {creds}"}, timeout=30,
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def stk_push(self, phone_number, amount, account_reference, description):
        from integrations.utils.mpesa_helpers import format_phone_number

        if not self.is_configured():
            raise RuntimeError("Platform M-Pesa credentials are not configured (PLATFORM_MPESA_*).")
        phone = format_phone_number(phone_number)
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        password = base64.b64encode(f"{self.shortcode}{self.passkey}{timestamp}".encode()).decode()
        payload = {
            "BusinessShortCode": self.shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            # Whole shillings, rounded up so a .50 never leaves the invoice short.
            "Amount": int(Decimal(str(amount)).to_integral_value(rounding=ROUND_CEILING)),
            "PartyA": phone,
            "PartyB": self.shortcode,
            "PhoneNumber": phone,
            "CallBackURL": self.callback_url,
            "AccountReference": account_reference[:12],
            "TransactionDesc": description[:13],
        }
        logger.info("[PlatformMpesa] STK push → phone=%s amount=%s account=%s", phone, amount, account_reference)
        response = requests.post(
            f"{self.base_url}/mpesa/stkpush/v1/processrequest", json=payload,
            headers={"Authorization": f"Bearer {self._token()}"}, timeout=30,
        )
        if response.status_code >= 500:
            response.raise_for_status()
        return phone, response.json()


def _invoice_for(client, amount, hint=None):
    """
    The invoice a payment is for: the STK prompt's own invoice; else, for a
    paybill payment, the invoice of an STK prompt for the same amount sent in
    the last 15 minutes (the C2B confirmation of a prompt can beat its STK
    callback); else the unpaid invoice with that balance; else the latest
    unpaid renewal; else the latest unpaid one-off charge.
    """
    from billing.models import BillingSTKTransaction
    from invoicing.models import Invoice

    if hint is not None and not hint.is_paid:
        return hint
    recent = (
        BillingSTKTransaction.objects
        .filter(client=client, status=BillingSTKTransaction.PROCESSING,
                created_at__gte=timezone.now() - timedelta(minutes=15), invoice__is_paid=False)
        .select_related("invoice").order_by("-created_at")
    )
    for txn in recent:
        if abs(txn.amount - amount) <= AMOUNT_TOLERANCE:   # the prompt's own amount (may be a part payment)
            return txn.invoice
    unpaid = list(Invoice.objects.filter(client=client, is_paid=False).order_by("-created_at"))
    for inv in unpaid:
        if abs(inv.balance_due - amount) <= AMOUNT_TOLERANCE:
            return inv
    # No exact match: the subscription comes before an SMS bill or a fee. A
    # payment too big for a one-off charge alone may be a renewal paid ahead.
    renewals = [inv for inv in unpaid if inv.billing_period_months or inv.target_plan_id]
    if renewals:
        return renewals[0]
    if unpaid and amount > unpaid[0].balance_due + AMOUNT_TOLERANCE:
        return _renewal_invoice_for_amount(client, amount) or unpaid[0]
    return unpaid[0] if unpaid else None


def _renewal_invoice_for_amount(client, amount):
    """No open invoice: a payment that covers whole months of the plan pays for those months ahead."""
    from billing.plan_change import renewal_amount
    from invoicing.models import Invoice
    from subscriptions.models.client_subscription import ClientSubscription

    sub = ClientSubscription.objects.select_related("plan", "pending_plan").filter(client=client).first()
    if sub is None:
        return None
    plan = sub.renewal_plan
    months = 0
    for m in range(1, 25):
        if renewal_amount(plan, m, sub) <= amount + AMOUNT_TOLERANCE:
            months = m
    if not months:
        return None
    return Invoice.objects.create(
        client=client, subscription=sub, invoice_type="Regular",
        amount_due=renewal_amount(plan, months, sub), billing_period_months=months,
        invoice_description=f"{plan.name} — {months} month(s) renewal (paid by M-Pesa)",
        target_plan=sub.pending_plan,
    )


def settle_mpesa_payment(*, receipt, amount, source, account_reference="", msisdn="",
                         payer_name="", client=None, invoice=None, raw=None):
    """
    Record an M-Pesa payment once and apply it to the right invoice.
    Returns the MpesaBillingPayment, or None when this receipt was already handled.
    """
    from billing.models import MpesaBillingPayment
    from billing.services import apply_invoice_payment
    from clients.models import Client

    amount = Decimal(str(amount or 0))
    if client is None:
        account = normalize_account_ref(account_reference)
        client = Client.objects.filter(account_number=account).first() if account else None

    try:
        with transaction.atomic():
            record = MpesaBillingPayment.objects.create(
                receipt=receipt, source=source, status=MpesaBillingPayment.UNMATCHED, client=client,
                amount=amount, account_reference=(account_reference or "")[:100], msisdn=(msisdn or "")[:100],
                payer_name=(payer_name or "")[:150], raw_payload=raw or {},
            )
            if client is None:
                _alert_admin(record, "Paybill payment with an unknown account number")
                return record

            target = _invoice_for(client, amount, hint=invoice) or _renewal_invoice_for_amount(client, amount)
            record.invoice = target
            if target is None:
                record.status = MpesaBillingPayment.NO_INVOICE
                record.save(update_fields=["status", "invoice"])
                _alert_admin(record, "M-Pesa payment with nothing to apply it to")
                return record
            # Part payments: every payment counts toward the invoice; it's paid
            # once the total reaches amount_due (within the rounding tolerance).
            from invoicing.models import Invoice
            target = Invoice.objects.select_for_update().get(pk=target.pk)
            record.invoice = target
            target.amount_paid = (target.amount_paid or 0) + amount
            if target.amount_paid + AMOUNT_TOLERANCE < target.amount_due:
                target.save(update_fields=["amount_paid", "updated_at"])
                record.status = MpesaBillingPayment.PART_PAID
                record.save(update_fields=["status", "invoice"])
                part = True
            else:
                if target.amount_paid > target.amount_due + AMOUNT_TOLERANCE:
                    _alert_admin(record, f"M-Pesa payment over invoice {target.invoice_number} by "
                                         f"KES {target.amount_paid - target.amount_due:,.2f}")
                apply_invoice_payment(target, method="M-Pesa", reference=receipt)
                record.status = MpesaBillingPayment.APPLIED
                record.save(update_fields=["status", "invoice"])
                part = False
    except IntegrityError:
        logger.info("[PlatformMpesa] Receipt %s already handled — skipping duplicate %s", receipt, source)
        return None

    invoice_id = record.invoice_id
    if part:
        transaction.on_commit(lambda: _notify_part_paid(invoice_id, receipt, record))
        logger.info("[PlatformMpesa] %s %s: part payment of %s on invoice %s", source, receipt, amount,
                    record.invoice.invoice_number)
        return record
    transaction.on_commit(lambda: _notify_paid(invoice_id, receipt, record))
    logger.info("[PlatformMpesa] %s %s applied to invoice %s", source, receipt, record.invoice.invoice_number)
    return record


def _notify_paid(invoice_id, receipt, record):
    from billing.tasks import PLATFORM_ADMIN_RECIPIENT, send_payment_confirmation
    from notifications.services.dispatcher import NotificationDispatcher

    send_payment_confirmation.delay(invoice_id, receipt=receipt, amount=f"{Decimal(str(record.amount)):.2f}")
    client = record.client
    try:
        NotificationDispatcher().trigger(
            event="admin_payment_alert",
            recipient=PLATFORM_ADMIN_RECIPIENT,
            context={
                "client_name": f"{client.first_name} {client.last_name}",
                "organization_name": client.organization_name,
                "amount": f"{record.amount:,.2f}",
                "invoice_number": record.invoice.invoice_number,
                "mpesa_receipt": receipt,
                "payment_reference": receipt,
                "payment_date": timezone.localtime().strftime("%d %b %Y %H:%M"),
            },
        )
    except Exception:
        logger.exception("[PlatformMpesa] admin_payment_alert failed for %s", receipt)


def _notify_part_paid(invoice_id, receipt, record):
    """Client: receipt for this payment with paid-so-far and balance. Admin: a heads-up."""
    from billing.tasks import send_part_payment_confirmation
    send_part_payment_confirmation.delay(invoice_id, receipt=receipt, amount=f"{Decimal(str(record.amount)):.2f}")
    _alert_admin(record, f"Part payment on invoice {record.invoice.invoice_number} — "
                         f"balance KES {record.invoice.balance_due:,.2f}")


def _alert_admin(record, problem):
    """A payment that needs a human: log it loudly and SMS the platform admin."""
    logger.warning("[PlatformMpesa] %s: receipt=%s amount=%s account=%s",
                   problem, record.receipt, record.amount, record.account_reference)

    def send():
        from billing.tasks import PLATFORM_ADMIN_RECIPIENT
        from notifications.services.dispatcher import NotificationDispatcher
        client = record.client
        try:
            NotificationDispatcher().trigger(
                event="admin_payment_alert",
                recipient=PLATFORM_ADMIN_RECIPIENT,
                context={
                    "client_name": f"{client.first_name} {client.last_name}" if client else (record.payer_name or record.msisdn),
                    "organization_name": f"{client.organization_name if client else record.account_reference} — {problem}",
                    "amount": f"{record.amount:,.2f}",
                    "invoice_number": record.invoice.invoice_number if record.invoice_id else "—",
                    "mpesa_receipt": record.receipt,
                    "payment_reference": record.receipt,
                    "payment_date": timezone.localtime().strftime("%d %b %Y %H:%M"),
                },
            )
        except Exception:
            logger.exception("[PlatformMpesa] admin alert failed for %s", record.receipt)

    transaction.on_commit(send)
