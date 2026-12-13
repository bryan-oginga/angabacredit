import django.core.validators
from django.db import migrations, models

import tenant_accounts.models.tenant_user


class Migration(migrations.Migration):

    dependencies = [
        ("staff", "0003_backfill_staff_profiles"),
    ]

    operations = [
        migrations.AddField(
            model_name="staff",
            name="id_number",
            field=models.CharField(blank=True, default="", max_length=30),
        ),
        migrations.AddField(
            model_name="staff",
            name="date_of_birth",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="staff",
            name="address",
            field=models.CharField(blank=True, default="", help_text="Home address / location.", max_length=255),
        ),
        migrations.AddField(
            model_name="staff",
            name="id_document_front",
            field=models.FileField(blank=True, null=True, upload_to=tenant_accounts.models.tenant_user.tenant_staff_upload_path, validators=[django.core.validators.FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])]),
        ),
        migrations.AddField(
            model_name="staff",
            name="id_document_back",
            field=models.FileField(blank=True, null=True, upload_to=tenant_accounts.models.tenant_user.tenant_staff_upload_path, validators=[django.core.validators.FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])]),
        ),
    ]
