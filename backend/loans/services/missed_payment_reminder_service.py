"""
loans/services/missed_payment_reminder_service.py

Reminders for clients who are behind on a live loan: how many installments
they have missed and how much is in arrears. Runs inside the tenant's own
Loan Reminder automation (RepaymentReminderService), which decides when to
start and how often to repeat — Automations → Loan Reminder → "Remind clients
who miss payments". The Email/SMS channels follow Organization → Notifications
→ Missed Payment Reminder like every other event.
"""

import logging

from django.core.cache import cache
from django.db.models import Count, Min, Sum

from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature
from loans.services.payment_accounts import account_number_for

logger = logging.getLogger("loans.missed_payment_reminders")

EVENT = "loan_missed_payment"


class MissedPaymentReminderService:

    def send_for_tenant(self, tenant_schema, today, *, start_days, every_days, is_till, shortcode):
        """
        Call inside the tenant's schema_context. A loan is reminded when its
        oldest unpaid installment is `start_days` overdue, then every
        `every_days` after that, until it is no longer behind.
        """
        start_days, every_days = max(1, start_days or 1), max(1, every_days or 1)
        behind = (
            LoanRepaymentSchedule.objects
            .filter(
                is_paid=False,
                due_date__lt=today,
                loan__loan_status__in=[LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED],
            )
            .annotate(remaining=BALANCE_REMAINING_EXPR)
            .values("loan_id")
            .annotate(missed=Count("id"), arrears=Sum("remaining"), oldest=Min("due_date"))
        )

        due = []
        for row in behind:
            days_overdue = (today - row["oldest"]).days
            if days_overdue >= start_days and (days_overdue - start_days) % every_days == 0 \
                    and row["arrears"] and row["arrears"] > 0:
                due.append(row)
        if not due:
            return 0

        loans = LoanApplication.objects.select_related("applicant", "applicant__tenant_user").in_bulk(
            [row["loan_id"] for row in due]
        )
        signature = get_brand_signature()
        sent = 0
        for row in due:
            loan = loans.get(row["loan_id"])
            # Once per loan per day, even if the job is retried or re-run
            if loan is None or not cache.add(f"missed_reminder:{tenant_schema}:{loan.id}:{today}", 1, timeout=2 * 86400):
                continue
            if self._send(loan, row["missed"], row["arrears"], is_till, shortcode, signature):
                sent += 1

        logger.info("[MissedPayment] tenant=%s loans_due=%s sent=%s", tenant_schema, len(due), sent)
        return sent

    def _send(self, loan, missed, arrears, is_till, shortcode, signature):
        member = loan.applicant
        tenant_user = getattr(member, "tenant_user", None)
        if not tenant_user or not (tenant_user.email or tenant_user.phone_number):
            return False

        try:
            NotificationDispatcher().trigger(
                event=EVENT,
                recipient={
                    "email": tenant_user.email,
                    "phone_number": tenant_user.phone_number,
                    "name": tenant_user.first_name or "Client",
                },
                context={
                    "member_name":     tenant_user.first_name or "Client",
                    "loan_ref":        loan.application_ref,
                    "missed_count":    missed,
                    "arrears_amount":  f"{float(arrears):,.1f}",
                    "outstanding_balance": f"{float(loan.outstanding_balance):,.1f}",
                    "is_till":         is_till,
                    "till_number":     shortcode if is_till else "",
                    "paybill_number":  shortcode if not is_till else "",
                    "account_number":  account_number_for(member, loan),
                    "brand_signature": signature,
                },
            )
        except Exception:
            logger.exception("[MissedPayment] Failed for loan=%s", loan.id)
            return False
        return True
