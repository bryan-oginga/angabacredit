from celery import shared_task
import logging
from django_tenants.utils import schema_context
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature, get_contact_phone
from loans.tasks.disbursement_notification import _fmt_money, _organization_contact

logger = logging.getLogger("loans.guarantor_notice")


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def send_guarantor_notice_task(self, tenant_schema: str, loan_id: int):
    """
    Tells each of a loan's guarantors, once the loan is approved, that they are
    guaranteeing it. Each tenant switches this on/off (and per channel) under
    Organization → Notifications → Guarantor Notice; the dispatcher enforces it.
    """
    with schema_context(tenant_schema):
        from loans.models.loan_application import LoanApplication

        try:
            loan = LoanApplication.objects.select_related("applicant", "loan_product").get(id=loan_id)
        except LoanApplication.DoesNotExist:
            logger.error("Loan %s not found in schema %s", loan_id, tenant_schema)
            return

        guarantors = list(loan.guarantors.select_related("member"))
        if not guarantors:
            return

        organization_name, enquiries_email = _organization_contact()
        base_context = {
            "member_name":       loan.applicant.full_name,
            "loan_ref":          loan.application_ref,
            "loan_product_name": loan.loan_product.name,
            "principal_amount":  _fmt_money(loan.principal_amount),
            "total_repayment":   _fmt_money(loan.total_repayment),
            "organization_name": organization_name,
            "enquiries_email":   enquiries_email or "",
            "brand_signature":   get_brand_signature(),
            "contact_phone":     get_contact_phone(),
        }

        for g in guarantors:
            # A guarantor who is also a member may have no contact typed on the loan
            phone = g.phone_number or (g.member.phone_number if g.member else None)
            email = g.email or (g.member.email if g.member else None)
            name = g.full_name or (g.member.full_name if g.member else "")
            if not phone and not email:
                logger.warning("Loan %s guarantor %s has no phone/email — skipping", loan_id, g.id)
                continue

            NotificationDispatcher().trigger(
                event="loan_guarantor_notice",
                recipient={"email": email, "phone_number": phone, "name": name},
                context={**base_context, "guarantor_name": name.split(" ")[0] if name else "Sir/Madam"},
            )

        logger.info("Guarantor notices sent | loan=%s | guarantors=%s", loan.id, len(guarantors))
