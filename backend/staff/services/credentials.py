"""
Reset a staff member's password and send the new login by email and SMS.

Run inside the staff member's tenant schema: the login link, organisation
name and SMS sender all come from the current tenant. Used by the tenant's
own Staff page and by the platform admin portal (clients → Resend login).

The password lives on the GlobalUser, which can be shared across tenants
(identity reuse by phone), so a reset changes it everywhere that person
logs in — callers show `other_tenants` before resetting.
"""
from django.conf import settings
import logging
import secrets
import string

from django.db import connection

from lendpoint.common.masking import mask_email, mask_phone

logger = logging.getLogger(__name__)


def generate_password(length=6):
    """A staff member's new password, e.g. "hd7k4m" — see lendpoint.common.easy_password."""
    from lendpoint.common.easy_password import easy_password
    return easy_password(length)


def other_tenants(tenant_user):
    """Names of the other organisations this person logs in to with the same account."""
    from django_tenants.utils import schema_context
    from clients.models import Client
    from tenant_accounts.models.tenant_user import TenantUser

    names = []
    here = connection.schema_name
    for client in Client.objects.exclude(schema_name__in=["public", here]).only("schema_name", "organization_name"):
        with schema_context(client.schema_name):
            if TenantUser.objects.filter(user_id=tenant_user.user_id).exists():
                names.append(client.organization_name)
    return names


def send_new_credentials(tenant_user):
    """Set a new password and send it. Returns {"email_sent", "sms_sent", "login_url"}."""
    from notifications.services.dispatcher import NotificationDispatcher
    from notifications.services.sms_signature import get_brand_signature
    from notifications.services.sms_service import SMSService
    from settings.models.organization_profile import OrganizationProfile
    from staff.utils.tenant_login_url import build_tenant_login_url

    password = generate_password()
    auth_user = tenant_user.user
    auth_user.set_password(password)
    auth_user.save(update_fields=["password"])

    login_url = build_tenant_login_url()
    email = tenant_user.email or auth_user.email
    phone = tenant_user.phone_number
    profile = OrganizationProfile.objects.filter(id=1).first()
    organization_name = (profile.trading_name or profile.organization_name) if profile else settings.PLATFORM_NAME

    email_sent = False
    if email:
        try:
            NotificationDispatcher().trigger(
                event="staff_credentials",
                recipient=email,
                context={
                    "first_name": tenant_user.first_name,
                    "email": email,
                    "password": password,
                    "login_url": login_url,
                    "organization_name": organization_name,
                    "role_display": tenant_user.get_role_display(),
                    "is_reset": True,
                    "brand_signature": get_brand_signature(),
                },
                send_sms=False,
            )
            email_sent = True
            logger.info("[ResendCredentials] Email sent to %s", mask_email(email))
        except Exception as exc:
            logger.warning("[ResendCredentials] Email failed for %s: %s", mask_email(email), exc)

    sms_sent = False
    if phone:
        try:
            SMSService().send_raw(
                phone,
                f"Hi {tenant_user.first_name}, your staff login for {organization_name}: {login_url} "
                f"Email: {email} Password: {password} Please change your password after you log in.",
                essential=True,
            )
            sms_sent = True
            logger.info("[ResendCredentials] SMS sent to %s", mask_phone(phone))
        except Exception as exc:
            logger.warning("[ResendCredentials] SMS failed for %s: %s", mask_phone(phone), exc)

    return {"email_sent": email_sent, "sms_sent": sms_sent, "login_url": login_url}
