import django.core.validators
from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0061_registration_fee_collection'),
    ]

    operations = [
        migrations.AddField(
            model_name='financialsettings',
            name='late_payment_penalty_type',
            field=models.CharField(
                choices=[('flat', 'Flat amount'), ('percent', '% of principal')],
                default='percent',
                help_text="Whether late_payment_penalty_rate is a % of the overdue installment or a flat amount.",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name='financialsettings',
            name='late_payment_penalty_rate',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('2.00'),
                help_text="Penalty charged once on an overdue installment: a % of the installment, or a flat "
                          "amount when late_payment_penalty_type is 'flat'. Products with their own penalty "
                          "rules use those instead.",
                max_digits=12,
                validators=[django.core.validators.MinValueValidator(Decimal('0.00'))],
            ),
        ),
    ]
