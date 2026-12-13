import django.contrib.postgres.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0010_loans_charge_permission"),
    ]

    operations = [
        migrations.AddField(
            model_name="tenantuser",
            name="contact_changed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="tenantuser",
            name="admin_restrictions",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.CharField(max_length=64), blank=True, default=list, size=None),
        ),
    ]
