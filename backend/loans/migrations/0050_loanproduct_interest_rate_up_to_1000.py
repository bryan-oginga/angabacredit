from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0049_alter_loanauditlog_event_type"),
    ]

    operations = [
        migrations.AlterField(
            model_name="loanproduct",
            name="interest_rate",
            field=models.DecimalField(
                decimal_places=2, max_digits=6,
                validators=[django.core.validators.MinValueValidator(Decimal("0")),
                            django.core.validators.MaxValueValidator(Decimal("1000"))],
            ),
        ),
    ]
