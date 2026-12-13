from django.db import migrations, models

import settings.models.governance_settings


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0059_limit_disbursement_to_funds'),
    ]

    operations = [
        # Existing workspaces get every built-in format, as before.
        migrations.AddField(
            model_name='governancesettings',
            name='payment_account_formats',
            field=models.JSONField(blank=True, default=settings.models.governance_settings.default_payment_account_formats),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='payment_account_custom',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='payment_account_display',
            field=models.CharField(blank=True, default='id_number', max_length=60),
        ),
    ]
