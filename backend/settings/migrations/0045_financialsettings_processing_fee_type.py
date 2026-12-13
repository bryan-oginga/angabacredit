from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0044_financialsettings_rollover_enabled'),
    ]

    operations = [
        # Existing rows default to "flat", so every organization keeps charging
        # exactly what it charges today.
        migrations.AddField(
            model_name='financialsettings',
            name='loan_processing_fee_type',
            field=models.CharField(
                choices=[('flat', 'Flat amount'), ('percent', '% of principal')],
                default='flat',
                help_text="Whether loan_processing_fee is a flat amount or a % of the loan principal.",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name='financialsettings',
            name='loan_processing_fee',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('500.00'),
                help_text="Organization-wide default processing fee: a currency amount, or a % of principal "
                          "when loan_processing_fee_type is 'percent'. Used when a loan product doesn't set its own.",
                max_digits=12,
                validators=[django.core.validators.MinValueValidator(Decimal('0.00'))],
            ),
        ),
    ]
