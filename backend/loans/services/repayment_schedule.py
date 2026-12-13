from datetime import timedelta
from django_tenants.utils import schema_context
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from settings.utils import tenant_localdate



class RepaymentScheduleService:
    """
    Utility for reminders — fetches installments due today or in 2 days.
    Used by scheduled tasks, not by the payment flow.
    """

    def __init__(self, tenant):
        self.tenant = tenant

    def get_due_schedules(self) -> list:
        """
        Return list of (schedule, reminder_type) tuples for:
          - T_MINUS_2: due in 2 days
          - DUE_TODAY: due today
        """
        with schema_context(self.tenant.schema_name):
            # Computed inside schema_context — needs this tenant's own
            # LocalizationSettings.timezone. timezone.now().date() would give
            # the UTC calendar day instead, which can be a day stale for a
            # tenant east of UTC and send "due today" reminders a day late.
            today = tenant_localdate()
            reminder_dates = {
                "T_MINUS_2": today + timedelta(days=2),
                "DUE_TODAY": today,
            }

            schedules = (
                LoanRepaymentSchedule.objects
                .select_related("loan", "loan__applicant", "loan__applicant__tenant_user")
                .filter(
                    is_paid=False,
                    due_date__in=reminder_dates.values(),
                    loan__loan_status__in=[
                        LoanApplication.LoanStatus.APPROVED,
                        LoanApplication.LoanStatus.DISBURSED,
                        LoanApplication.LoanStatus.ACTIVE,
                    ],
                )
                .order_by("due_date", "loan__id")
            )

        return [
            (
                schedule,
                "T_MINUS_2" if schedule.due_date == reminder_dates["T_MINUS_2"] else "DUE_TODAY",
            )
            for schedule in schedules
        ]