from django.db import models
from colorfield.fields import ColorField
import logging
import uuid
import os
from django.db import connection
from django.core.validators import FileExtensionValidator
from lendpoint.storage_paths import tenant_prefixed_path

logger = logging.getLogger(__name__)



def tenant_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "organization_profile", unique_name)


def default_organization_name():
    """The workspace's own company name (clients.Client), so a new workspace never starts as "My Organization"."""
    from django.db import connection
    return getattr(getattr(connection, "tenant", None), "organization_name", "") or "My Organization"



def default_sender_email():
    from django.conf import settings
    return settings.DEFAULT_FROM_EMAIL

class OrganizationProfile(models.Model):
    """Basic organization information and branding"""

    organization_name = models.CharField(max_length=255)
    trading_name = models.CharField(max_length=255, blank=True, null=True)

    registration_number = models.CharField(max_length=100, blank=True, null=True)
    tax_identification_number = models.CharField(max_length=100, blank=True, null=True)

    primary_email = models.EmailField()
    support_email = models.EmailField(blank=True, null=True)

    primary_phone = models.CharField(max_length=15)
    support_phone = models.CharField(max_length=15, blank=True, null=True)

    physical_address = models.TextField(blank=True, null=True)
    postal_address = models.CharField(max_length=255, blank=True, null=True)

    city = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, default='Kenya')
    website = models.CharField(max_length=255, blank=True, null=True)

    # Notification email branding — lets each tenant set their own sender identity
    notification_from_name  = models.CharField(max_length=255, blank=True, null=True,
        help_text="Display name used as the email sender (e.g. 'Sunshine Microfinance Support'). Defaults to organization name.")
    notification_from_email = models.EmailField(blank=True, null=True, default=default_sender_email,
        help_text="Sender of notification emails; must be a sender verified in Brevo. Defaults to settings.DEFAULT_FROM_EMAIL (support@<BASE_DOMAIN>).")
    # Where client messages (activation, new password) send clients to sign in. Blank: the
    # LendPoint app. Set: the organization's own site, and the LendPoint app is never mentioned.
    client_sign_in_url = models.URLField(max_length=255, blank=True, default="")

    # Branding
    logo = models.ImageField(upload_to=tenant_upload_path, null=True, blank=True, validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png'])])
    brand_primary_color = ColorField(max_length=27, default='#194335FF', format='hexa')
    brand_secondary_color = ColorField(max_length=27, default='#9AD147FF', format='hexa')
    brand_accent_color = ColorField(
        max_length=27, default='#042C22FF', format='hexa', blank=True, null=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Organization Profile"
        verbose_name_plural = "Organization Profiles"

    def __str__(self):
        return self.organization_name