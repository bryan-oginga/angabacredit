import logging
from notifications.services.dispatcher import NotificationDispatcher
from settings.utils import tenant_localdate

logger = logging.getLogger("loans.repayment_reminders")


class NotificationService:
    def __init__(self, tenant_schema):
        self.tenant_schema = tenant_schema
        self.dispatcher = NotificationDispatcher()

    def send(self, schedule, reminder_type):
        member = schedule.loan.applicant
        tenant_user = member.tenant_user if member else None

        if not tenant_user or (not tenant_user.email and not tenant_user.phone_number):
            return False

        if self._already_sent(schedule, reminder_type):
            return False

        context = self._build_context(schedule, tenant_user)
        recipient = self._build_recipient(tenant_user)
        event_name = f"loan_repayment_{reminder_type.lower()}"

        try:
            self.dispatcher.trigger(event=event_name, recipient=recipient, context=context)
            self._log_sent(schedule, reminder_type, event_name)
            logger.info(
                f"[LoanReminder] Notification sent: tenant={self.tenant_schema}, "
                f"loan={schedule.loan.id}, installment={schedule.installment_number}, type={reminder_type}"
            )
            return True
        except Exception as e:
            logger.exception(
                f"[LoanReminder] Failed to dispatch: loan_id={schedule.loan.id}, error={str(e)}"
            )
            return False

    def _already_sent(self, schedule, reminder_type):
        from notifications.models import NotificationLog
        today = tenant_localdate()
        event_name = f"loan_repayment_{reminder_type.lower()}"
        return NotificationLog.objects.filter(
            event=event_name, reference_id=str(schedule.id), created_at__date=today
        ).exists()

    def _log_sent(self, schedule, reminder_type, event_name):
        from notifications.models import NotificationLog
        tenant_user = schedule.loan.applicant.tenant_user
        NotificationLog.objects.create(
            event=event_name,
            reference_type="loan_repayment_schedule",
            reference_id=str(schedule.id),
            recipient_email=tenant_user.email,
            recipient_phone=tenant_user.phone_number,
            status="sent",
            metadata={
                "loan_id": schedule.loan.id,
                "installment_number": schedule.installment_number,
                "reminder_type": reminder_type,
                "due_date": str(schedule.due_date),
            },
        )

    def _build_context(self, schedule, tenant_user):
        return {
            "member_name": tenant_user.first_name or "Client",
            "loan_ref": schedule.loan.application_ref,
            "amount_due": float(schedule.total_due),
            "due_date": schedule.due_date.strftime("%B %d, %Y"),
            "installment": schedule.installment_number,
            "principal": float(schedule.principal_due),
            "interest": float(schedule.interest_due),
            "penalty": float(schedule.penalty_amount) if schedule.penalty_amount else 0,
        }

    def _build_recipient(self, tenant_user):
        return {
            "email": tenant_user.email,
            "phone_number": tenant_user.phone_number,
            "name": tenant_user.first_name or "Client",
            "user_id": tenant_user.id,
        }
