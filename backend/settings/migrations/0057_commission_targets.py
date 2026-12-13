from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0056_governancesettings_loan_officers_see_branch_loans'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='client_commission_target',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='staff_commission_target',
            field=models.PositiveIntegerField(default=0),
        ),
    ]
