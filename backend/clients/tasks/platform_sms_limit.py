import logging

from celery import shared_task
from django_tenants.utils import get_public_schema_name, schema_context

logger = logging.getLogger("clients.platform_sms")


@shared_task(name="clients.notify_platform_sms_limit")
def notify_platform_sms_limit(client_id: int, tenant_schema: str, allowance: dict):
    """
    Tell a client they're near / at their SMS allowance on LendPoint's SMS
    account: email + SMS to the organisation contact (sent from the platform,
    so the cap itself never blocks it) and an in-app alert for their admins.
    """
    kind = allowance.get("kind", "limit_reached")
    event = "platform_sms_limit_reached" if kind == "limit_reached" else "platform_sms_limit_warning"

    with schema_context(get_public_schema_name()):
        from clients.models import Client
        from notifications.services.dispatcher import NotificationDispatcher
        client = Client.objects.filter(pk=client_id).first()
        if client is None:
            return
        context = {
            "first_name": client.first_name or "there",
            "organization_name": client.organization_name,
            "subdomain": client.subdomain,
            "account_number": client.account_number,
            "used": allowance.get("used"),
            "limit": allowance.get("limit"),
            "trial": allowance.get("trial"),
            "period_label": allowance.get("period_label"),
        }
        try:
            NotificationDispatcher().trigger(event=event, recipient=client, context=context)
        except Exception:
            logger.exception("[PlatformSMS] %s email/SMS failed for %s", event, tenant_schema)

    title = "SMS limit reached" if kind == "limit_reached" else "SMS allowance almost used"
    message = (
        f"You've used {allowance.get('used')} of {allowance.get('limit')} SMS on LendPoint's SMS account "
        f"({allowance.get('period_label')}). "
        + ("Client messages are paused. " if kind == "limit_reached" else "")
        + "Contact LendPoint to raise your limit, or add your own SMS account and sender ID under Integrations → SMS to keep sending without limits."
    )
    try:
        with schema_context(tenant_schema):
            from notifications.services.push_service import push_notification
            from tenant_accounts.models import TenantUser
            for user_id in TenantUser.objects.filter(role="business_admin", is_active=True) \
                    .values_list("user_id", flat=True):
                push_notification(event_type="system_alert", user_id=user_id, title=title, message=message,
                                  data={"link": "/integrations"}, priority="high")
    except Exception:
        logger.exception("[PlatformSMS] in-app alert failed for %s", tenant_schema)
