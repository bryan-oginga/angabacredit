from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0051_loanproduct_charges"),
    ]

    operations = [
        migrations.AddField(
            model_name="penaltyrule",
            name="cap_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True,
                                      help_text="Stop once the loan's penalties reach this amount (e.g. 3000)."),
        ),
        migrations.AddField(
            model_name="loanproduct",
            name="other_cycles",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="loanapplication",
            name="cycle_override",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
    ]
