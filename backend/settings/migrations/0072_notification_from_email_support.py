"""Send every email from Angaba's own address (settings.DEFAULT_FROM_EMAIL,
support@<BASE_DOMAIN>, verified in Brevo) instead of LendPoint's noreply."""
from django.conf import settings as dj_settings
from django.db import migrations, models

import settings.models.organization_profile


def use_support_sender(apps, schema_editor):
    OrganizationProfile = apps.get_model("settings", "OrganizationProfile")
    for profile in OrganizationProfile.objects.all():
        current = (profile.notification_from_email or "").strip().lower()
        if not current or current.startswith("noreply@") or current.endswith("lendpoint.africa"):
            profile.notification_from_email = dj_settings.DEFAULT_FROM_EMAIL
            profile.save(update_fields=["notification_from_email"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0071_interest_commission"),
    ]

    operations = [
        migrations.AlterField(
            model_name="organizationprofile",
            name="notification_from_email",
            field=models.EmailField(
                blank=True, null=True, max_length=254,
                default=settings.models.organization_profile.default_sender_email,
                help_text="Sender of notification emails; must be a sender verified in Brevo. Defaults to settings.DEFAULT_FROM_EMAIL (support@<BASE_DOMAIN>).",
            ),
        ),
        migrations.RunPython(use_support_sender, migrations.RunPython.noop),
    ]
