from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("settings", "0066_credit_admins_own_collection_sheet")]

    operations = [
        migrations.AddField(
            model_name="governancesettings",
            name="require_mpesa_code",
            field=models.BooleanField(
                default=False,
                help_text="M-Pesa repayments and payouts recorded by staff must carry the transaction code."),
        ),
    ]
