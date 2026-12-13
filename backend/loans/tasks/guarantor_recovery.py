"""
Daily at 08:45 EAT, after penalties and maturity actions: each tenant's
guarantor recovery (loans.services.guarantor_recovery), plus the SMS/email
that tells the guarantor and the borrower about each recovery.
"""
import logging

from celery import shared_task
from django.core.cache import cache
from django_tenants.utils import schema_context

logger = logging.getLogger("loans.guarantor_recovery")


@shared_task(name="loans.tasks.guarantor_recovery.run_guarantor_recovery", time_limit=3600, soft_time_limit=3300)
def run_guarantor_recovery():
    if not cache.add("task_lock:run_guarantor_recovery", "1", timeout=3600):
        return {"status": "SKIPPED"}
    from django_tenants.utils import get_tenant_model
    from loans.services.guarantor_recovery import run_for_tenant

    totals = {"recovered": 0, "failed": 0}
    try:
        tenants = get_tenant_model().objects.exclude(schema_name="public").filter(status="active").only("schema_name")
        for tenant in tenants:
            try:
                with schema_context(tenant.schema_name):
                    result = run_for_tenant()
                for key in totals:
                    totals[key] += result.get(key, 0)
            except Exception:
                logger.exception("[GuarantorRecovery] failed for tenant %s", tenant.schema_name)
    finally:
        cache.delete("task_lock:run_guarantor_recovery")
    return {"status": "OK", **totals}


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def send_guarantor_recovery_notice_task(self, tenant_schema: str, recovery_id: int):
    """Tell the guarantor what was taken from their account, and the borrower that their guarantor paid."""
    with schema_context(tenant_schema):
        from finance.services.member_accounts import label
        from loans.models.guarantor_recovery import GuarantorRecovery
        from loans.models.loan_application import BALANCE_REMAINING_EXPR
        from loans.tasks.disbursement_notification import _fmt_money, _organization_contact
        from notifications.services.dispatcher import NotificationDispatcher
        from notifications.services.sms_signature import get_brand_signature, get_contact_phone
        from django.db.models import Sum

        row = (GuarantorRecovery.objects.select_related("loan__applicant", "member", "guarantor", "account_type")
               .filter(pk=recovery_id).first())
        if row is None:
            logger.error("GuarantorRecovery %s not found in schema %s", recovery_id, tenant_schema)
            return
        loan, borrower, guarantor = row.loan, row.loan.applicant, row.member
        left = loan.repayment_schedule.filter(is_paid=False).annotate(left=BALANCE_REMAINING_EXPR).aggregate(
            t=Sum("left"))["t"] or 0
        organization_name, enquiries_email = _organization_contact()
        context = {
            "member_name":       borrower.full_name,
            "guarantor_full_name": guarantor.full_name,
            "loan_ref":          loan.application_ref,
            "amount":            _fmt_money(row.amount),
            "account_label":     label(row.account_type),
            "days_late":         row.days_late,
            "balance_remaining": _fmt_money(left),
            "organization_name": organization_name,
            "enquiries_email":   enquiries_email or "",
            "brand_signature":   get_brand_signature(),
            "contact_phone":     get_contact_phone(),
        }

        g_name = guarantor.full_name or ""
        g_phone = row.guarantor.phone_number or guarantor.phone_number
        g_email = row.guarantor.email or guarantor.email
        if g_phone or g_email:
            NotificationDispatcher().trigger(
                event="loan_guarantor_recovery",
                recipient={"email": g_email, "phone_number": g_phone, "name": g_name},
                context={**context, "guarantor_name": g_name.split(" ")[0] if g_name else "Sir/Madam"},
            )
        if borrower.phone_number or borrower.email:
            b_name = borrower.full_name or ""
            NotificationDispatcher().trigger(
                event="loan_guarantor_recovery_borrower",
                recipient={"email": borrower.email, "phone_number": borrower.phone_number, "name": b_name},
                context={**context, "borrower_name": b_name.split(" ")[0] if b_name else "Sir/Madam"},
            )
