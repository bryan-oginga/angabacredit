"""
loans/services/repayment_reminder_service.py

Sends loan repayment reminders to members with upcoming due dates.
Uses NotificationDispatcher (same pattern as PenaltyService).
"""

import logging
from datetime import timedelta

from django.utils import timezone
from django_tenants.utils import get_tenant_model, schema_context

from integrations.models import TenantMpesaConfig
from loans.models.repayment_schedule import LoanRepaymentSchedule
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import SYCAMORE_SCHEMA, get_contact_phone
from settings.utils import tenant_localdate
from loans.services.payment_accounts import account_number_for

logger = logging.getLogger("loans.repayment_reminders")

# Sycamore's M-Pesa till (Buy Goods, not Paybill) is hardcoded rather than
# pulled from TenantMpesaConfig.shortcode — production request, not a config
# migration. Every other tenant keeps resolving its own configured shortcode.
SYCAMORE_TILL_NUMBER = "5692190"


def payment_instruction(tenant_schema, default=""):
    """(is_till, number) that reminders tell clients to pay to: the primary
    M-Pesa config's till or paybill. Call inside the tenant's schema."""
    if tenant_schema == SYCAMORE_SCHEMA:
        return True, SYCAMORE_TILL_NUMBER
    config = TenantMpesaConfig.primary()
    if not config:
        return False, default
    return config.is_till, config.pay_number or default


class RepaymentReminderService:

    DEFAULT_DAYS_BEFORE_DUE = 3

    def run_daily(self, tenant_schema=None, days_before_due=None):
        """
        tenant_schema/days_before_due are set when invoked from a tenant's own
        ScheduledJob-driven PeriodicTask (Manage Schedules → Loan Reminder).
        When absent (the fixed global CELERY_BEAT_SCHEDULE entry), every
        tenant is processed using its own ScheduledJob setting — this is a
        safety net for tenants that haven't opened the Automations page yet,
        it does not override per-tenant configuration.
        """
        Tenant = get_tenant_model()

        if tenant_schema:
            try:
                tenants = [Tenant.objects.get(schema_name=tenant_schema)]
            except Tenant.DoesNotExist:
                logger.warning("[LoanReminder] Unknown tenant_schema=%s — skipping", tenant_schema)
                return {"total_sent": 0, "total_failed": 0, "tenants_processed": 0}
        else:
            tenants = list(Tenant.objects.exclude(schema_name="public").filter(
                status__in=["active", "suspended"]
            ).only("schema_name", "id"))

        total_sent = 0
        total_failed = 0
        tenants_processed = 0

        for tenant in tenants:
            try:
                # Only trust the passed-in days_before_due when this run is
                # scoped to that one tenant — for the global loop each tenant
                # must resolve its own setting.
                override = days_before_due if tenant_schema else None
                sent = self._process_tenant(tenant, override, scoped=bool(tenant_schema))
                if sent is None:
                    continue  # loan_reminder disabled for this tenant
                total_sent += sent
                tenants_processed += 1
                logger.info(
                    "[LoanReminder] tenant=%s sent=%s",
                    tenant.schema_name, sent,
                )
            except Exception as e:
                total_failed += 1
                logger.exception(
                    "[LoanReminder] Failed for tenant=%s: %s",
                    tenant.schema_name, e,
                )

        return {
            "total_sent":        total_sent,
            "total_failed":      total_failed,
            "tenants_processed": tenants_processed,
        }

    # ------------------------------------------------------------------ #

    def _resolve_job(self):
        """
        This tenant's own ScheduledJob("loan_reminder"), read inside an active
        schema_context. Returns False if the tenant has disabled the
        automation (caller skips the tenant), or None if the tenant hasn't
        bootstrapped automations yet — registry defaults then apply.
        """
        from automations.models import ScheduledJob

        job = ScheduledJob.objects.filter(job_key="loan_reminder").first()
        if job is not None and not job.enabled:
            return False
        return job

    # ------------------------------------------------------------------ #

    def _process_tenant(self, tenant, days_before_due, scoped=True):
        sent_count = 0

        with schema_context(tenant.schema_name):
            job = self._resolve_job()
            # The global fallback run leaves tenants with their own scheduled
            # job to that job, so reminders go out at the tenant's "Send at"
            if not scoped and job and job.celery_task_id:
                return None
            if job is False:
                logger.info(
                    "[LoanReminder] tenant=%s — loan_reminder automation disabled, skipping",
                    tenant.schema_name,
                )
                return None

            if job is not None:
                advance_days = job.advance_days
                on_due_day = job.remind_on_due_day
            else:
                advance_days = [days_before_due or self.DEFAULT_DAYS_BEFORE_DUE]
                on_due_day = True

            # Computed inside schema_context — needs this tenant's own
            # LocalizationSettings.timezone; timezone.now().date() is always
            # the UTC calendar day and can send "due today" reminders a day
            # late for a tenant east of UTC.
            today = tenant_localdate()
            advance_dates = {today + timedelta(days=d) for d in advance_days}

            schedules = self._get_due_schedules(today, advance_dates, on_due_day)

            logger.info(
                "[LoanReminder] tenant=%s days_before=%s on_due_day=%s schedules_found=%s",
                tenant.schema_name, advance_days, on_due_day, len(schedules),
            )

            # One lookup per tenant, reused for every reminder sent below —
            # matches the same TenantMpesaConfig.primary() convention
            # used by integrations/services/mpesa_stk_service.py.
            # A till (Buy Goods) needs no account number; a paybill does.
            is_till, shortcode = payment_instruction(tenant.schema_name)
            contact_phone = get_contact_phone()

            for schedule in schedules:
                reminder_type = "DUE_TODAY" if schedule.due_date == today else "ADVANCE"
                if self._send_reminder(
                    schedule, reminder_type, tenant.schema_name,
                    is_till, shortcode, contact_phone,
                ):
                    sent_count += 1

            # Clients already behind — on the tenant's own start/repeat rhythm
            if job is not None and job.overdue_reminders_enabled:
                from loans.services.missed_payment_reminder_service import MissedPaymentReminderService
                sent_count += MissedPaymentReminderService().send_for_tenant(
                    tenant.schema_name, today,
                    start_days=job.overdue_start_days, every_days=job.overdue_every_days,
                    is_till=is_till, shortcode=shortcode,
                )

        return sent_count

    # ------------------------------------------------------------------ #

    def _get_due_schedules(self, today, advance_dates, on_due_day=True):
        # Skips rows already reminded for this window — otherwise a beat
        # misfire or manual re-trigger the same day (or the global fallback
        # run after the tenant's own) re-sends the identical SMS/email. Each
        # advance offset lands on a different day, so "advance reminder sent
        # in the last 20h" means this run's one already went out.
        due_dates = set(advance_dates) | ({today} if on_due_day else set())
        if not due_dates:
            return []
        recent = timezone.now() - timedelta(hours=20)
        rows = LoanRepaymentSchedule.objects.select_related(
            "loan",
            "loan__applicant",
            "loan__applicant__tenant_user",
        ).filter(
            is_paid=False,
            due_date__in=due_dates,
            loan__loan_status__in=["Approved", "Disbursed", "Active"],
        ).order_by("due_date", "loan__id")
        return [
            s for s in rows
            if (s.reminder_today_sent_at is None if s.due_date == today
                else s.reminder_advance_sent_at is None or s.reminder_advance_sent_at < recent)
        ]

    # ------------------------------------------------------------------ #

    def _send_reminder(self, schedule, reminder_type, tenant_schema, is_till, shortcode, contact_phone):
        """
        Build context and recipient then hand off to NotificationDispatcher.
        Returns True if dispatched successfully, False otherwise.
        """
        try:
            member     = schedule.loan.applicant
            tenant_user = getattr(member, "tenant_user", None) if member else None

            if not tenant_user:
                logger.warning(
                    "[LoanReminder] No tenant_user for schedule_id=%s — skipping",
                    schedule.id,
                )
                return False

            if not tenant_user.email and not getattr(tenant_user, "phone_number", None):
                logger.warning(
                    "[LoanReminder] No contact info for schedule_id=%s — skipping",
                    schedule.id,
                )
                return False

            context = {
                "member_name":       tenant_user.first_name or "Client",
                "loan_ref":          schedule.loan.application_ref,
                "installment":       schedule.installment_number,
                # What's still owed on this installment (net of part payments),
                # and on the whole loan. Comma-grouped, 1 decimal place — the
                # tenant's existing convention (loans/tasks/disbursement_notification.py).
                "amount_due":        f"{float(schedule.balance_remaining):,.1f}",
                "outstanding_balance": f"{float(schedule.loan.outstanding_balance):,.1f}",
                "due_date":          schedule.due_date.strftime("%B %d, %Y"),
                "reminder_type":     reminder_type,
                "is_till":           is_till,
                "till_number":       shortcode if is_till else "",
                "paybill_number":    shortcode if not is_till else "",
                "account_number":    account_number_for(member, schedule.loan),
                "contact_phone":     contact_phone,
            }

            recipient = {
                "email":        tenant_user.email,
                "phone_number": getattr(tenant_user, "phone_number", None),
                "name":         tenant_user.first_name or "Client",
            }

            # Choose event key based on reminder type. "loan_repayment_reminder"
            # is the generic advance-notice template (works for any
            # days_before_due, not just a fixed 2) — see template_map.py.
            event = (
                "loan_repayment_reminder"
                if reminder_type == "ADVANCE"
                else "loan_repayment_reminder_today"
            )

            NotificationDispatcher().trigger(
                event=event,
                recipient=recipient,
                context=context,
            )

            if reminder_type == "ADVANCE":
                schedule.reminder_advance_sent_at = timezone.now()
                schedule.save(update_fields=["reminder_advance_sent_at"])
            else:
                schedule.reminder_today_sent_at = timezone.now()
                schedule.save(update_fields=["reminder_today_sent_at"])

            logger.info(
                "[LoanReminder] Sent %s | tenant=%s | loan=%s | installment=%s",
                reminder_type, tenant_schema,
                schedule.loan.id, schedule.installment_number,
            )
            return True

        except Exception as e:
            logger.exception(
                "[LoanReminder] Failed sending reminder: "
                "tenant=%s, schedule_id=%s, loan_id=%s, error=%s",
                tenant_schema, schedule.id, schedule.loan.id, e,
            )
            return False