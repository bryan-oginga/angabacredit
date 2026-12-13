import logging
from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger("loans.tasks.mark_overdue")


def _notify_overdue(loan, tenant_schema):
    """Best-effort member notification — a failed send must not block the
    loan from being marked overdue."""
    from notifications.services.dispatcher import NotificationDispatcher

    member = loan.applicant
    tenant_user = getattr(member, "tenant_user", None) if member else None
    if not tenant_user or (not tenant_user.email and not tenant_user.phone_number):
        return

    context = {
        "member_name":         tenant_user.first_name or "Client",
        "loan_ref":            loan.application_ref,
        "due_date":            loan.due_date.strftime("%B %d, %Y") if loan.due_date else "",
        # Comma-grouped, 1 decimal place — matches the tenant's existing
        # message convention (see loans/tasks/disbursement_notification.py).
        "outstanding_balance": f"{float(loan.outstanding_balance):,.1f}",
    }
    recipient = {
        "email":        tenant_user.email,
        "phone_number": tenant_user.phone_number,
        "name":         tenant_user.first_name or "Client",
    }
    try:
        NotificationDispatcher().trigger(event="loan_overdue", recipient=recipient, context=context)
    except Exception:
        logger.exception(
            "[OverdueTask] Notification failed | tenant=%s | loan=%s",
            tenant_schema, loan.id,
        )


@shared_task(
    bind=True,
    name="loans.tasks.mark_overdue.mark_overdue_loans_task",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 300},
    time_limit=3600,
    soft_time_limit=3300,
)
def mark_overdue_loans_task(self):
    """
    Daily task — sets is_overdue=True on LoanApplication records where
    due_date < today and loan_status is Active or Disbursed.
    Runs across all tenants.
    """
    lock_key = "task_lock:mark_overdue_loans_task"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[OverdueTask] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}
    try:
        from django_tenants.utils import get_tenant_model, schema_context
        from loans.models.loan_application import LoanApplication
        from settings.utils import tenant_localdate

        Tenant = get_tenant_model()
        tenants = Tenant.objects.exclude(schema_name="public").filter(
            status__in=["active", "suspended"]
        ).only("schema_name", "id")
        total_marked = 0
        tenant_count = tenants.count()

        logger.info("[OverdueTask] Starting — tenants=%s", tenant_count)

        for tenant in tenants:
            try:
                with schema_context(tenant.schema_name):
                    # Computed per-tenant, inside schema_context — each tenant
                    # has its own LocalizationSettings.timezone, and
                    # timezone.now().date() is always the UTC calendar day
                    # regardless, which lags a tenant east of UTC near their
                    # local midnight and delays marking loans overdue.
                    today = tenant_localdate()

                    # Iterate (rather than bulk .update()) so each newly-overdue
                    # loan's member gets notified — the whole point of flagging
                    # a loan overdue is that the customer needs to hear about it.
                    newly_overdue = LoanApplication.objects.filter(
                        due_date__lt=today,
                        loan_status__in=[
                            LoanApplication.LoanStatus.ACTIVE,
                            LoanApplication.LoanStatus.DISBURSED,
                        ],
                        is_overdue=False,
                    ).select_related("applicant__tenant_user")

                    updated = 0
                    for loan in newly_overdue:
                        loan.is_overdue = True
                        loan.save(update_fields=["is_overdue"])
                        _notify_overdue(loan, tenant.schema_name)
                        from loans.services.first_term_alert import alert as first_term_alert
                        first_term_alert(loan, "overdue")
                        updated += 1

                    # A due date moved forward (agreed correction, rollover): clear stale flags
                    # so nothing reads the loan as overdue with no instalment past due.
                    from loans.models.repayment_schedule import LoanRepaymentSchedule
                    past_due = LoanRepaymentSchedule.objects.filter(
                        is_paid=False, due_date__lt=today).values("loan_id")
                    LoanApplication.objects.filter(is_overdue=True, due_date__gte=today).exclude(
                        id__in=past_due).update(is_overdue=False)

                    total_marked += updated
                    if updated:
                        logger.info(
                            "[OverdueTask] tenant=%s marked=%s",
                            tenant.schema_name, updated,
                        )
            except Exception as e:
                logger.exception(
                    "[OverdueTask] Failed for tenant=%s: %s",
                    tenant.schema_name, e,
                )

        logger.info(
            "[OverdueTask] Complete — total_marked=%s, tenants=%s",
            total_marked, tenant_count,
        )
        return {"total_marked": total_marked, "tenants": tenant_count}
    finally:
        cache.delete(lock_key)
