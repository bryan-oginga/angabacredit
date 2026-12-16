from django.conf import settings
import logging
from datetime import date, timedelta

from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger("staff.tasks.collection_month_end_summary")


def _previous_month(today: date) -> date:
    return (today.replace(day=1) - timedelta(days=1)).replace(day=1)


@shared_task(
    bind=True,
    name="staff.tasks.collection_month_end_summary.send_collection_month_end_summary_task",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 300},
    time_limit=3600,
    soft_time_limit=3300,
)
def send_collection_month_end_summary_task(self):
    """
    Runs on the 1st of each month (see CELERY_BEAT_SCHEDULE) — sends every
    active loan officer a summary of the month that just closed: target,
    collected, pending, collection rate. Uses the same shared calculation
    as every other performance view (staff.services.collection_performance),
    so these numbers can never disagree with what the officer already saw
    on My Performance during the month.
    """
    lock_key = "task_lock:send_collection_month_end_summary_task"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[MonthEndSummary] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}
    try:
        from django_tenants.utils import get_tenant_model, schema_context
        from tenant_accounts.models.tenant_user import TenantUser
        from notifications.services.dispatcher import NotificationDispatcher
        from notifications.services.sms_signature import get_brand_signature
        from settings.models.organization_profile import OrganizationProfile
        from settings.utils import tenant_localdate
        from staff.services.collection_performance import build_performance_summary

        Tenant = get_tenant_model()
        tenants = Tenant.objects.exclude(schema_name="public").filter(
            status__in=["active", "suspended"]
        ).only("schema_name", "id")

        total_sent = 0
        for tenant in tenants:
            try:
                with schema_context(tenant.schema_name):
                    today = tenant_localdate()
                    closed_month = _previous_month(today)
                    next_month = today.replace(day=1)

                    officers = TenantUser.objects.filter(role="loan_officer", is_active=True)
                    if not officers.exists():
                        continue

                    profile = OrganizationProfile.objects.filter(id=1).first()
                    organization_name = (
                        (profile.trading_name or profile.organization_name) if profile else settings.PLATFORM_NAME
                    )
                    brand_signature = get_brand_signature()
                    month_label = closed_month.strftime("%B %Y")
                    next_month_label = next_month.strftime("%B %Y")

                    for officer in officers:
                        summary = build_performance_summary(officer, closed_month)
                        # Nothing to report — no target was ever set and
                        # nothing was collected — skip rather than send an
                        # empty, noisy "you collected KES 0 of KES 0" email.
                        if summary["target_amount"] == 0 and summary["collected_amount"] == 0:
                            continue

                        recipient = {
                            "email": officer.email or None,
                            "phone_number": officer.phone_number or None,
                            "name": officer.full_name,
                        }
                        if not recipient["email"] and not recipient["phone_number"]:
                            continue

                        rate = float(summary["collection_rate"])
                        bar_color = "#194335" if rate >= 100 else "#b45309" if rate >= 50 else "#b91c1c"

                        try:
                            NotificationDispatcher().trigger(
                                event="collection_month_end_summary",
                                recipient=recipient,
                                context={
                                    "officer_name": officer.first_name,
                                    "organization_name": organization_name,
                                    "month_label": month_label,
                                    "next_month_label": next_month_label,
                                    "target_amount": f"{summary['target_amount']:,.2f}",
                                    "collected_amount": f"{summary['collected_amount']:,.2f}",
                                    "pending_amount": f"{summary['pending_amount']:,.2f}",
                                    "collection_rate": f"{rate:.0f}",
                                    "bar_color": bar_color,
                                    "brand_signature": brand_signature,
                                },
                            )
                            total_sent += 1
                        except Exception:
                            logger.exception(
                                "[MonthEndSummary] Failed to notify officer | tenant=%s | officer=%s",
                                tenant.schema_name, officer.id,
                            )
            except Exception:
                logger.exception("[MonthEndSummary] Tenant failed | tenant=%s", tenant.schema_name)

        logger.info("[MonthEndSummary] Done — sent=%s", total_sent)
        return {"status": "OK", "sent": total_sent}
    finally:
        cache.delete(lock_key)
