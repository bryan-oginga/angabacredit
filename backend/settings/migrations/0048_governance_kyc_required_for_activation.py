from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0047_alter_financialsettings_membership_registration_fee'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='kyc_required_for_activation',
            field=models.BooleanField(default=True, help_text="When on, a client's KYC must be marked verified before they can be activated."),
        ),
    ]
