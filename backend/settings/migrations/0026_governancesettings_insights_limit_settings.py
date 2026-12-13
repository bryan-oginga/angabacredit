from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0025_api_access_on_paid_professional'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='insights_first_loan_cap',
            field=models.DecimalField(decimal_places=2, default=Decimal('50000.00'), help_text='Largest first loan the statement analysis recommends, for its best score band. Lower bands get a share of it (e.g. 60% at scores 60-74).', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('1000.00'))]),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='insights_monthly_interest_rate',
            field=models.DecimalField(decimal_places=2, default=Decimal('20.00'), help_text='Monthly interest (%) on the one-month loan the recommended limit is sized for. The limit leaves room to repay principal plus this interest.', max_digits=5, validators=[django.core.validators.MinValueValidator(Decimal('0.00')), django.core.validators.MaxValueValidator(Decimal('100.00'))]),
        ),
    ]
