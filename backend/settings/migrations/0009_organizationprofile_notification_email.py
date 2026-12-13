from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0008_remove_financialsettings_loan_processing_fee_rate_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='organizationprofile',
            name='notification_from_name',
            field=models.CharField(
                blank=True, null=True, max_length=255,
                help_text="Display name used as the email sender. Defaults to organization name.",
            ),
        ),
        migrations.AddField(
            model_name='organizationprofile',
            name='notification_from_email',
            field=models.EmailField(
                blank=True, null=True,
                help_text="Verified sender email for notifications. Leave blank to use the platform default.",
            ),
        ),
    ]
