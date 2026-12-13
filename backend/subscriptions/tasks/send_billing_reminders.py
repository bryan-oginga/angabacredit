import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

# Monthly billing is three friendly messages per cycle:
#   1. here — "your invoice is ready" (PDF attached), 2 days before the due
#      date (day 28 of a 30-day cycle)
#   2. clients.flag_overdue_subscriptions — "payment due today" the day
#      after the due date, when the 5-day grace period starts
#   3. clients.send_overdue_final_notice — last reminder the day before the
#      grace period ends and the workspace is paused
REMINDER_DAYS_BEFORE = (2,)


@shared_task(bind=True, name="subscriptions.send_upcoming_billing_reminders", max_retries=3)
def send_upcoming_billing_reminders(self):
    """
    Daily beat task — for every active, non-trial subscription whose
    next_billing_date is exactly REMINDER_DAYS_BEFORE days away, ensure an
    invoice exists for that cycle and send an email+SMS reminder with the
    invoice PDF attached. Exact-date matching means each reminder goes out
    once per cycle; paid invoices are skipped.
    Runs in the public schema (ClientSubscription/Invoice are public models).
    """
    lock_key = "task_lock:send_upcoming_billing_reminders"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[BillingCycle] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        from clients.models.client import Client
        from subscriptions.models.client_subscription import ClientSubscription
        from invoicing.models import Invoice
        from billing.tasks import send_billing_reminder

        today = timezone.localdate()
        target_dates = [today + timezone.timedelta(days=d) for d in REMINDER_DAYS_BEFORE]

        due_soon = ClientSubscription.objects.select_related("client", "plan").filter(
            next_billing_date__in=target_dates,
            subscription_status="active",
            is_trial=False,
            is_cancelled=False,
            client__status=Client.Status.ACTIVE,
            client__is_active=True,
        )

        count = 0
        for sub in due_soon:
            try:
                client = sub.client
                invoice = Invoice.objects.filter(
                    subscription=sub, due_date=sub.next_billing_date, billing_period_months__gt=0
                ).first()

                if invoice is None:
                    plan = sub.renewal_plan
                    yearly = plan.billing_cycle == "yearly"
                    invoice = Invoice.objects.create(
                        client=client,
                        subscription=sub,
                        amount_due=sub.cycle_amount(plan),  # agreed discount included
                        invoice_type="Regular",
                        invoice_description=f"{plan.name} renewal",
                        due_date=sub.next_billing_date,
                        billing_period_months=12 if yearly else 1,
                        target_plan=sub.pending_plan,
                    )
                    from billing.sms_billing import attach_sms
                    attach_sms(invoice)

                if invoice.is_paid:
                    continue

                send_billing_reminder.delay(client.id, invoice.id)
                count += 1
            except Exception as exc:
                logger.error(
                    "[BillingCycle] Failed to prep reminder for %s: %s",
                    sub.client.account_number, exc,
                )

        logger.info("[BillingCycle] Queued %d billing reminder(s).", count)
        return {"queued": count}
    finally:
        cache.delete(lock_key)
