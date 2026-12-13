from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0050_loanproduct_interest_rate_up_to_1000"),
    ]

    operations = [
        migrations.AddField(
            model_name="loanproduct",
            name="charges",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
