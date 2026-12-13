from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0043_client_sign_in_url'),
    ]

    operations = [
        # Existing organizations already offer rollover, so their saved rows
        # start ON; the default then flips to OFF for brand-new tenants, like
        # the other optional fee/policy switches.
        migrations.AddField(
            model_name='financialsettings',
            name='rollover_enabled',
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name='financialsettings',
            name='rollover_enabled',
            field=models.BooleanField(default=False, help_text="Master switch for manual loan rollover. When off, the per-client rollover flag and the Rollover action are hidden and staff can't roll a loan over by hand. A product's at-maturity rollover is its own setting and isn't affected."),
        ),
    ]
