import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger("tenantaudit")

# The request log records every API call. Page views (reads) are only useful
# for a while; logins, failures and anything that changed data are kept.
PAGE_VIEW_RETENTION_DAYS = 90
READ_METHODS = ["GET", "HEAD", "OPTIONS"]


def _prune(model, cutoff):
    return model.objects.filter(
        category="access", action="view", created_at__lt=cutoff, metadata__method__in=READ_METHODS,
    ).delete()[0]


@shared_task
def prune_page_view_logs():
    """Weekly: drop request-log page views older than 90 days, every tenant + public."""
    from django_tenants.utils import get_tenant_model, schema_context
    from publicaudit.models.audit_log import PublicAuditLog
    from tenantaudit.models.audit_log import TenantAuditLog

    cutoff = timezone.now() - timedelta(days=PAGE_VIEW_RETENTION_DAYS)
    total = _prune(PublicAuditLog, cutoff)
    for tenant in get_tenant_model().objects.exclude(schema_name="public").only("schema_name"):
        try:
            with schema_context(tenant.schema_name):
                total += _prune(TenantAuditLog, cutoff)
        except Exception:
            logger.exception("[AuditPrune] failed for %s", tenant.schema_name)
    logger.info("[AuditPrune] removed %d page-view rows older than %s", total, cutoff.date())
    return total
