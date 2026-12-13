from celery import shared_task
import logging
from django_tenants.utils import schema_context
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature

logger = logging.getLogger("loans.completion_notification")


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def send_loan_completion_notification_task(self, tenant_schema: str, loan_id: int):
    """
    Sends the "loan fully repaid" notification (SMS + email) the moment a
    loan's outstanding balance reaches zero. Fired from
    GeneralLedgerService.record_repayment() right after the ledger/loan
    status update commits — covers every repayment channel (M-Pesa C2B,
    USSD, manual) since they all funnel through that one service.
    """
    with schema_context(tenant_schema):
        from loans.models.loan_application import LoanApplication

        try:
            loan = LoanApplication.objects.select_related(
                "applicant", "applicant__tenant_user"
            ).get(id=loan_id)
        except LoanApplication.DoesNotExist:
            logger.error("Loan %s not found in schema %s", loan_id, tenant_schema)
            return

        applicant = loan.applicant
        if not applicant.email and not applicant.phone_number:
            logger.warning(
                "Loan %s applicant has no email/phone — skipping completion notification",
                loan_id,
            )
            return

        recipient = {
            "email":        applicant.email,
            "phone_number": applicant.phone_number,
            "name":         applicant.full_name,
        }
        context = {
            "member_name":   applicant.full_name,
            "loan_ref":        loan.application_ref,
            "brand_signature": get_brand_signature(),
        }

        NotificationDispatcher().trigger(event="loan_fully_repaid", recipient=recipient, context=context)

        logger.info("Loan completion notification sent | loan=%s", loan.id)
