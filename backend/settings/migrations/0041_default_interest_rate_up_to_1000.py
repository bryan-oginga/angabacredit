from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0040_crb_reporting_on_professional"),
    ]

    operations = [
        migrations.AlterField(
            model_name="financialsettings",
            name="default_loan_interest_rate",
            field=models.DecimalField(
                decimal_places=2, default=Decimal("12.00"), max_digits=6,
                validators=[django.core.validators.MinValueValidator(Decimal("0.00")),
                            django.core.validators.MaxValueValidator(Decimal("1000.00"))],
            ),
        ),
    ]
