import logging
from celery import shared_task
from notifications.services.dispatcher import NotificationDispatcher
from django.conf import settings
from datetime import datetime
from urllib.parse import urlparse
from django_tenants.utils import schema_context
from communications.services.context_service import APP_LINKS

logger = logging.getLogger("clients")


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 45})
def send_welcome_client_async(self, client_id, admin_email, raw_password, tenant_user_id):
    from clients.models import Client
    from tenant_accounts.models.tenant_user import TenantUser

    try:
        with schema_context("public"):
            client = Client.objects.get(id=client_id)
            logger.info(f"Loaded client: {client.organization_name} (email: {client.organization_email})")

        with schema_context(client.schema_name):
            # Look up by PK, not user__email: the tenant's admin email
            # (TenantUser.email, e.g. the org's contact address) can
            # legitimately diverge from the linked GlobalUser.email when
            # _create_auth_user reuses an existing GlobalUser matched by
            # phone number (cross-tenant identity reuse is by design) —
            # that reused user keeps its own email, so a user__email
            # lookup 404s even though the row exists.
            admin_user = TenantUser.objects.select_related("user").get(
                id=tenant_user_id
            )
            logger.info(
                f"Loaded admin user: {admin_user.full_name} "
                f"(email: {admin_user.user.email}, phone: {admin_user.phone_number})"
            )

            admin_first_name   = admin_user.first_name
            admin_phone_number = admin_user.phone_number
            admin_full_name    = admin_user.full_name

        platform_name      = getattr(settings, "PLATFORM_NAME", "Our Platform")
        social_media_link  = getattr(settings, "SOCIAL_MEDIA_LINK", "#")
        help_center_link   = getattr(settings, "HELP_CENTER", "#")
        support_email      = getattr(settings, "SUPPORT_EMAIL", "support@example.com")
        tenant_url_scheme  = getattr(settings, "TENANT_URL_SCHEME", "https")
        base_domain        = getattr(settings, "BASE_DOMAIN", "localhost")
        current_year       = datetime.now().year

        site_url    = getattr(settings, "SITE_URL", f"http://{base_domain}")
        parsed_site = urlparse(site_url)
        base_netloc = parsed_site.netloc or base_domain

        tenant_domain          = f"{client.subdomain}.{base_netloc}"
        tenant_dashboard_link  = f"{tenant_url_scheme}://{tenant_domain}"
        tenant_admin_link      = f"{tenant_url_scheme}://{tenant_domain}/admin-portal/"
        subscription_plan      = "Trial"

        context = {
            "client_name":            client.organization_name,
            "admin_name":             admin_first_name,
            "tenant_dashboard_link":  tenant_dashboard_link,
            "tenant_admin_link":      tenant_admin_link,
            "tenant_subdomain":       tenant_domain,
            "admin_email":            admin_email,
            "temporary_password":     raw_password,
            "platform_name":          platform_name,
            "subscription_plan":      subscription_plan,
            "social_media_link":      social_media_link,
            "help_center_link":       help_center_link,
            "support_email":          support_email,
            "current_year":           current_year,
            **APP_LINKS,
        }

        class WelcomeRecipient:
            def __init__(self, email, phone_number, name):
                self.email        = email
                self.phone_number = phone_number
                self.name         = name

            def __str__(self):
                return f"{self.name} ({self.email})"

        recipient = WelcomeRecipient(
            email=admin_email,
            phone_number=admin_phone_number,
            name=admin_first_name,
        )

        logger.info(f"Sending welcome notification to: {recipient}")

        # Must run inside the tenant schema so the dispatcher's SMS lookup
        # hits integrations_smsconfig in the tenant schema (table exists,
        # just no rows yet for a new tenant) instead of the public schema
        # where the table doesn't exist.
        with schema_context(client.schema_name):
            NotificationDispatcher().trigger(
                event="client_welcome",
                recipient=recipient,
                context=context,
            )

        logger.info(f"[NOTIFY_TASK] Welcome notification sent for client={client.subdomain}")

        try:
            from subscriptions.presets import display_name_for_slug
            plan_name = display_name_for_slug(client.plan_slug)
            NotificationDispatcher().trigger(
                event="admin_trial_signup_alert",
                recipient={"email": None, "phone_number": "0799043853", "name": "Admin"},
                context={
                    "organization_name": client.organization_name,
                    "plan_name": plan_name,
                },
            )
        except Exception:
            logger.exception(f"[NOTIFY_TASK] Failed to send admin_trial_signup_alert for client={client.subdomain}")

    except Exception as e:
        logger.error(
            f"[NOTIFY_TASK] Failed to send welcome notification for client={client_id}: {e}",
            exc_info=True,
        )
        raise self.retry(exc=e)