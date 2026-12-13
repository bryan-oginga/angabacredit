from decimal import Decimal
import logging
from celery import shared_task

logger = logging.getLogger('billing')

# Platform owner — receives an SMS/email alert whenever a tenant payment or
# trial signup happens, so they can follow up without checking the admin
# portal. Not tenant-specific; deliberately hardcoded per product request.
PLATFORM_ADMIN_RECIPIENT = {
    "email": None,
    "phone_number": "0799043853",
    "name": "Admin",
}


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def process_paystack_event(self, reference, verified_data):
    """
    Reconcile a Paystack transaction against a verified payload — either
    from the /transaction/verify/ API (status-poll path) or a
    'charge.success' webhook event's `data` object. Both shapes carry the
    same fields we need (status, amount, paid_at, gateway_response).

    Idempotent: if the transaction is already COMPLETED, this is a no-op,
    so it's safe to call from both the webhook and the frontend status-poll
    fallback without double-reactivating or double-notifying.
    """
    from billing.models import PaystackTransaction
    from notifications.services.dispatcher import NotificationDispatcher
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    try:
        txn = PaystackTransaction.objects.select_related('client', 'invoice', 'invoice__subscription').get(reference=reference)
    except PaystackTransaction.DoesNotExist:
        logger.error("[Paystack] Transaction not found: %s", reference)
        return

    if txn.is_terminal:
        return

    paystack_status = verified_data.get("status")

    if paystack_status == "success":
        paid_at_raw = verified_data.get("paid_at") or verified_data.get("paidAt")
        paid_at = parse_datetime(paid_at_raw) if paid_at_raw else timezone.now()

        txn.mark_completed(
            gateway_response=verified_data.get("gateway_response", ""),
            paystack_receipt=str(verified_data.get("id", "")) or reference,
            paid_at=paid_at,
        )

        from django.db import transaction
        from billing.services import apply_invoice_payment

        with transaction.atomic():
            invoice = apply_invoice_payment(txn.invoice, method="Paystack", reference=reference)
        client = txn.client

        context = {
            "client_name": f"{client.first_name} {client.last_name}",
            "organization_name": client.organization_name,
            "amount": str(txn.amount),
            "currency": invoice.currency or "KES",
            "invoice_number": invoice.invoice_number,
            "mpesa_receipt": txn.paystack_receipt or "N/A",
            "payment_date": timezone.now().strftime("%d %b %Y %H:%M"),
        }
        send_payment_confirmation(invoice.id, receipt=txn.paystack_receipt or reference)

        try:
            NotificationDispatcher().trigger(
                event="admin_payment_alert",
                recipient=PLATFORM_ADMIN_RECIPIENT,
                context={**context, "payment_reference": reference},
            )
        except Exception:
            logger.exception("[Paystack] Failed to send admin_payment_alert for %s", reference)

        logger.info("[Paystack] Payment completed: %s", reference)
    elif paystack_status in ("failed", "abandoned", "reversed"):
        txn.mark_failed(gateway_response=verified_data.get("gateway_response", paystack_status))
        logger.warning("[Paystack] Payment failed: %s | status=%s", reference, paystack_status)
    else:
        logger.info("[Paystack] Non-terminal status for %s: %s", reference, paystack_status)


@shared_task
def send_payment_confirmation(invoice_id, receipt=None, amount=None):
    """
    Email (paid PDF receipt attached) + SMS the client that `invoice` is
    paid and how long their workspace is now covered. Shared by Paystack
    reconciliation and the admin's manual mark-paid.
    """
    from django.utils import timezone
    from invoicing.models import Invoice
    from invoicing.utils.generate_invoice_pdf import render_invoice_pdf
    from notifications.services.dispatcher import NotificationDispatcher

    invoice = Invoice.objects.select_related("client", "subscription").get(pk=invoice_id)
    client = invoice.client
    sub = invoice.subscription

    attachments = []
    pdf = render_invoice_pdf(invoice)
    if pdf:
        attachments = [(f"RECEIPT-{invoice.invoice_number}.pdf", pdf, "application/pdf")]

    context = {
        "client_name": f"{client.first_name} {client.last_name}",
        "first_name": client.first_name or "there",
        "organization_name": client.organization_name,
        # This payment (the last part, when the invoice was paid in parts) and the invoice in full.
        "amount": f"{Decimal(str(amount)) if amount else invoice.amount_due:,.2f}",
        "invoice_total": f"{invoice.amount_due:,.2f}",
        "currency": invoice.currency or "KES",
        "total_paid": f"{max(invoice.amount_paid or 0, invoice.amount_due):,.2f}",
        "balance": "0.00",
        "paid_in_parts": bool(amount) and Decimal(str(amount)) + 1 < invoice.amount_due,
        "invoice_number": invoice.invoice_number,
        "mpesa_receipt": receipt or invoice.payment_reference or invoice.payment_method or "N/A",
        "payment_date": timezone.localtime().strftime("%d %b %Y %H:%M"),
        "paid_until": sub.next_billing_date.strftime("%d %b %Y") if sub and sub.next_billing_date else "—",
    }
    try:
        NotificationDispatcher().trigger(
            event="payment_received",
            recipient=client,
            context=context,
            attachments=attachments,
        )
        logger.info("[PaymentConfirmation] Sent for invoice=%s", invoice.invoice_number)
    except Exception:
        logger.exception("[PaymentConfirmation] Failed for invoice=%s", invoice.invoice_number)


@shared_task
def send_part_payment_confirmation(invoice_id, receipt=None, amount=None):
    """
    Email (invoice PDF showing paid so far and balance) + SMS the client that a
    part payment was received, with what is still owed and how to pay it.
    """
    from django.utils import timezone
    from billing.mpesa import paybill_number
    from invoicing.models import Invoice
    from invoicing.utils.generate_invoice_pdf import render_invoice_pdf
    from notifications.services.dispatcher import NotificationDispatcher

    invoice = Invoice.objects.select_related("client").get(pk=invoice_id)
    client = invoice.client
    pdf = render_invoice_pdf(invoice)
    attachments = [(f"INVOICE-{invoice.invoice_number}.pdf", pdf, "application/pdf")] if pdf else []
    context = {
        "client_name": f"{client.first_name} {client.last_name}",
        "first_name": client.first_name or "there",
        "organization_name": client.organization_name,
        "amount": f"{Decimal(str(amount or 0)):,.2f}",
        "invoice_number": invoice.invoice_number,
        "invoice_total": f"{invoice.amount_due:,.2f}",
        "currency": invoice.currency or "KES",
        "total_paid": f"{invoice.amount_paid:,.2f}",
        "balance": f"{invoice.balance_due:,.2f}",
        "due_date": invoice.due_date.strftime("%d %b %Y") if invoice.due_date else "—",
        "paybill": paybill_number() if (invoice.currency or "KES") == "KES" else "",
        "account_number": client.account_number,
        "mpesa_receipt": receipt or "N/A",
        "payment_date": timezone.localtime().strftime("%d %b %Y %H:%M"),
    }
    try:
        NotificationDispatcher().trigger(event="invoice_part_paid", recipient=client, context=context,
                                         attachments=attachments)
        logger.info("[PartPayment] Sent for invoice=%s balance=%s", invoice.invoice_number, invoice.balance_due)
    except Exception:
        logger.exception("[PartPayment] Failed for invoice=%s", invoice.invoice_number)


@shared_task
def send_billing_reminder(client_id, invoice_id):
    """Send a billing reminder email/SMS N days before the invoice is due, with the invoice PDF attached."""
    from clients.models.client import Client
    from invoicing.models import Invoice
    from invoicing.utils.generate_invoice_pdf import render_invoice_pdf
    from notifications.services.dispatcher import NotificationDispatcher
    from billing.mpesa import paybill_for

    try:
        client = Client.objects.get(id=client_id)
        invoice = Invoice.objects.get(id=invoice_id, client=client, is_paid=False)
    except (Client.DoesNotExist, Invoice.DoesNotExist):
        logger.warning("[BillingReminder] Client %s or invoice %s not found / already paid", client_id, invoice_id)
        return

    context = {
        "client_name": f"{client.first_name} {client.last_name}",
        "organization_name": client.organization_name,
        "amount_due": f"{invoice.balance_due:,.2f}",   # what's left (part payments counted)
        "currency": invoice.currency or "KES",
        "invoice_number": invoice.invoice_number,
        "due_date": invoice.due_date.strftime("%d %b %Y") if invoice.due_date else "N/A",
        "days_until_due": invoice.days_until_due,
        "account_number": client.account_number,
        "paybill_number": paybill_for(client),
    }

    attachments = []
    try:
        pdf = render_invoice_pdf(invoice)
        if pdf:
            attachments = [(f"INVOICE-{invoice.invoice_number}.pdf", pdf, "application/pdf")]
    except Exception:
        logger.exception("[BillingReminder] PDF generation failed for invoice=%s — sending without attachment", invoice.invoice_number)

    try:
        NotificationDispatcher().trigger(
            event="billing_reminder",
            recipient=client,
            context=context,
            attachments=attachments,
        )
        logger.info("[BillingReminder] Sent for client=%s invoice=%s", client.schema_name, invoice.invoice_number)
    except Exception:
        logger.exception("[BillingReminder] Failed for client=%s invoice=%s", client_id, invoice_id)


# One-off invoices (billing_period_months 0, no plan change — e.g. a migration
# or onboarding fee billed on its own) aren't tied to the renewal date, so the
# subscription reminders never cover them. Remind on the due date and again a
# few days later while still unpaid; nothing is sent when the invoice is issued.
ONE_OFF_REMINDER_DAYS_AFTER_DUE = (0, 3)


@shared_task(name="billing.send_one_off_invoice_reminders")
def send_one_off_invoice_reminders():
    from django.utils import timezone
    from invoicing.models import Invoice

    today = timezone.localdate()
    dates = [today - timezone.timedelta(days=d) for d in ONE_OFF_REMINDER_DAYS_AFTER_DUE]
    due = Invoice.objects.filter(is_paid=False, billing_period_months=0, target_plan__isnull=True,
                                 due_date__in=dates).select_related("client")
    count = 0
    for invoice in due:
        if invoice.client.status != invoice.client.Status.ACTIVE:
            continue
        send_billing_reminder.delay(invoice.client_id, invoice.pk)
        count += 1
    logger.info("[OneOffReminder] %d reminder(s) queued", count)
    return {"queued": count}


UPCOMING_INVOICE_WINDOW_DAYS = 7


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def generate_upcoming_invoices(self):
    """
    Daily beat task — proactively opens next period's Invoice for any
    active, paying (non-trial, non-cancelled) subscription whose
    next_billing_date is within UPCOMING_INVOICE_WINDOW_DAYS, so the tenant
    portal's Billing page has something to show and let them pay ahead of
    time instead of only reacting once they're already overdue.

    Idempotent per period: skips a subscription that already has an unpaid
    invoice with due_date >= its current next_billing_date, so this never
    creates duplicates on repeated daily runs.
    """
    from datetime import timedelta
    from django.core.cache import cache
    from django.utils import timezone
    from invoicing.models import Invoice
    from subscriptions.models.client_subscription import ClientSubscription
    from clients.models.client import Client

    from billing.sms_billing import attach_sms

    lock_key = "task_lock:generate_upcoming_invoices"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[UpcomingInvoices] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        today = timezone.localdate()
        horizon = today + timedelta(days=UPCOMING_INVOICE_WINDOW_DAYS)

        due_soon = ClientSubscription.objects.select_related("client", "plan", "pending_plan").filter(
            subscription_status="active",
            is_trial=False,
            is_cancelled=False,
            next_billing_date__lte=horizon,
            client__status=Client.Status.ACTIVE,
            client__is_active=True,
        )

        count = 0
        for sub in due_soon:
            already_open = Invoice.objects.filter(
                subscription=sub,
                is_paid=False,
                due_date__gte=sub.next_billing_date,
            ).exclude(billing_period_months=0, target_plan__isnull=True).exists()  # an SMS bill or fee isn't a renewal
            if already_open:
                continue
            # renewal_plan: a downgrade scheduled for this date bills the new plan.
            plan = sub.renewal_plan
            yearly = plan.billing_cycle == "yearly"
            try:
                invoice = Invoice.objects.create(
                    client=sub.client,
                    subscription=sub,
                    amount_due=sub.cycle_amount(plan),  # agreed discount included
                    invoice_type="Regular",
                    invoice_description=f"{plan.name} — upcoming renewal",
                    due_date=sub.next_billing_date,
                    billing_period_months=12 if yearly else 1,
                    target_plan=sub.pending_plan,
                )
                count += 1
                attach_sms(invoice)  # SMS sent since the last bill
            except Exception as exc:
                logger.error("[UpcomingInvoices] Failed to open invoice for %s: %s", sub.client.account_number, exc)

        logger.info("[UpcomingInvoices] Opened %d upcoming invoice(s).", count)
        return {"opened": count}
    finally:
        cache.delete(lock_key)


@shared_task(name="billing.bill_sms_for_prepaid_clients")
def bill_sms_for_prepaid_clients():
    """
    Monthly — clients paid up more than a month ahead have no renewal invoice
    coming to carry their SMS, so they get an SMS-only one.
    """
    from datetime import timedelta
    from django.utils import timezone
    from billing.sms_billing import sms_only_invoice
    from clients.models.client import Client
    from subscriptions.models.client_subscription import ClientSubscription

    subs = ClientSubscription.objects.select_related("client", "plan").filter(
        subscription_status="active", is_trial=False, is_cancelled=False,
        next_billing_date__gt=timezone.localdate() + timedelta(days=31 + UPCOMING_INVOICE_WINDOW_DAYS),
        client__status=Client.Status.ACTIVE, client__is_active=True,
    )
    count = 0
    for sub in subs:
        try:
            count += sms_only_invoice(sub) is not None
        except Exception:
            logger.exception("[SMSBilling] Failed for %s", sub.client.account_number)
    logger.info("[SMSBilling] Opened %d SMS invoice(s).", count)
    return {"opened": count}


@shared_task
def apply_scheduled_plan_changes():
    """
    Daily beat task — carries out downgrades whose paid period has ended
    (ClientSubscription.pending_plan) and drops upgrade invoices from
    checkouts the tenant walked away from. See billing.plan_change.
    """
    from billing.plan_change import apply_scheduled_plan_changes as apply_due, drop_stale_upgrade_invoices

    switched = apply_due()
    dropped = drop_stale_upgrade_invoices()
    logger.info("[PlanChange] Applied %d scheduled plan change(s); dropped %d stale upgrade invoice(s).", switched, dropped)
    return {"switched": switched, "dropped": dropped}


@shared_task(name="billing.sweep_pending_paystack")
def sweep_pending_paystack():
    """
    Settle Paystack checkouts nobody came back for (every 15 min).

    A transaction only leaves PROCESSING through the webhook or the payer's
    browser polling on return. Closed checkouts, and webhooks that never
    arrived, left rows "Processing" forever — and a payment whose webhook was
    lost never unlocked the lender. Ask Paystack about each one older than 15
    minutes: success → apply the payment (process_paystack_event, idempotent);
    abandoned/failed → FAILED; still undecided after 2 days → FAILED (timed out).
    """
    from datetime import timedelta
    from django.utils import timezone
    from billing.models import PaystackTransaction
    from billing.services import PlatformPaystackService

    now = timezone.now()
    pending = PaystackTransaction.objects.filter(
        status__in=[PaystackTransaction.PROCESSING, PaystackTransaction.INITIATED],
        created_at__lte=now - timedelta(minutes=15),
    ).order_by("created_at")[:100]
    if not pending:
        return "nothing pending"

    paystack = PlatformPaystackService()
    settled = 0
    for txn in pending:
        try:
            result = paystack.verify_transaction(txn.reference)
            data = result.get("data") or {}
            if result.get("status") and data:
                process_paystack_event(txn.reference, data)
        except Exception as exc:
            logger.warning("[Paystack sweep] Verify failed for %s: %s", txn.reference, exc)
        txn.refresh_from_db()
        if not txn.is_terminal and txn.created_at <= now - timedelta(days=2):
            txn.mark_failed(gateway_response="Timed out: checkout never completed")
        if txn.is_terminal:
            settled += 1
    return f"{settled} of {len(pending)} settled"
