import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0052_approvers_need_second_person'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='loan_cleared_commission_enabled',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='loan_cleared_commission_type',
            field=models.CharField(choices=[('flat', 'Flat amount'), ('percent', '% of first loan')], default='flat', max_length=10),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='loan_cleared_commission_amount',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), help_text="Earned by the loan's staff owner when a loan is fully repaid (amount, or % of the principal).", max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.00'))]),
        ),
    ]
