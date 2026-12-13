import logging
from celery import shared_task
from django_tenants.utils import schema_context
from members.models.member import Member
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature

logger = logging.getLogger("members.activation_notification")


@shared_task(
    bind=True,
    name="members.send_activation_notifications",
    max_retries=3,
    default_retry_delay=60,
)
def send_activation_notifications(self, member_id: int, schema_name: str, temp_password: str = None,
                                   event: str = "member_activation"):
    """
    event: which TEMPLATE_MAP entry to send — the first-time activation
    message by default, or "member_credentials_resent" for staff's
    "Send new password" on an already-active client.
    """
    logger.info(f"[Activation] Task started — member_id={member_id} has_password={temp_password is not None} event={event}")

    try:
        # Client is a public-schema model — look it up before entering the
        # tenant schema context, not nested inside it.
        try:
            from clients.models import Client
            client = Client.objects.get(schema_name=schema_name)
            organization_name = client.organization_name
            mobile_app_enabled = bool(client.mobile_app_enabled)
        except Exception:
            organization_name = schema_name
            mobile_app_enabled = False

        with schema_context(schema_name):
            member = (
                Member.objects
                .select_related("tenant_user", "tenant_user__user")
                .get(id=member_id)
            )
            tenant_user       = member.tenant_user
            global_user       = tenant_user.user
            member_first_name = tenant_user.first_name
            member_full_name  = tenant_user.full_name

            # ✅ Read email from tenant_user — global_user.email is mangled on deletion
            member_email = tenant_user.email
            member_phone = tenant_user.phone_number

            from integrations.models.ussd_configs import USSDProviderConfig
            ussd_config = USSDProviderConfig.objects.filter(is_active=True).first()
            # Tenant-scoped only — never show another tenant's or the
            # platform's USSD code as if it belonged to this organization.
            ussd_code = ussd_config.ussd_code if ussd_config else None

            if not global_user:
                logger.error(f"[Activation] Member {member_id} has no GlobalUser.")
                return

            if not member_email and not member_phone:
                logger.error(f"[Activation] Member {member_id} has no email or phone on tenant_user.")
                return

            # Members are pointed at the mobile app, not the web portal —
            # staff share the portal address only if a member asks for it.
            from communications.services.context_service import APP_DOWNLOAD_LINK, APP_LINKS
            from settings.models.organization_profile import OrganizationProfile
            profile = OrganizationProfile.objects.only("client_sign_in_url").first()
            # An organization with its own client portal never sends LendPoint app links.
            sign_in_url = (profile.client_sign_in_url if profile else "") or ""
            # The email's "Get the app" panel — only where the app will let them
            # in. Clients outside Kenya may get no SMS, so this email is how
            # they find the app.
            show_app = not sign_in_url and mobile_app_enabled and member.can_use_mobile()

            context = {
                "sign_in_url":       sign_in_url,
                "first_name":        member_first_name,
                "member_full_name":  member_full_name,
                "organization_name": organization_name,
                "phone_number":      member_phone,
                "email":             member_email,
                "app_download_link": APP_DOWNLOAD_LINK,
                "play_store_link":   APP_LINKS["play_store_link"],
                "show_app":          show_app,
                "ussd_code":         ussd_code,
                "brand_signature":   get_brand_signature(),
                **({"raw_password": temp_password} if temp_password else {}),
            }

            class Recipient:
                def __init__(self, email, phone_number, name):
                    self.email        = email
                    self.phone_number = phone_number
                    self.name         = name

                def __str__(self):
                    return self.name

            # NotificationDispatcher queries tenant-scoped tables
            # (NotificationPreferences, SMSConfig) — must run inside the
            # tenant schema context, not after it's exited.
            NotificationDispatcher().trigger(
                event=event,
                recipient=Recipient(
                    email=member_email,
                    phone_number=member_phone,
                    name=member_full_name,
                ),
                context=context,
            )

            logger.info(
                f"[Activation] Notifications dispatched — member_id={member_id} "
                f"schema={schema_name} email={member_email} password_included={temp_password is not None}"
            )

    except Member.DoesNotExist:
        logger.error(f"[Activation] Member {member_id} not found in schema '{schema_name}'")
    except Exception as exc:
        logger.exception(f"[Activation] Task failed — member_id={member_id}")
        raise self.retry(exc=exc)