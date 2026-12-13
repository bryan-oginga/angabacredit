from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0042_loancollateral_map_pin"),
    ]

    operations = [
        migrations.AddField(
            model_name="loanproduct", name="maturity_action",
            field=models.CharField(blank=True, default="", max_length=20, choices=[
                ("", "Nothing automatic"), ("flag", "Flag for review"), ("penalty", "Charge a penalty"),
                ("rollover", "Roll over"), ("rollover_penalty", "Charge a penalty and roll over"),
                ("write_off", "Write off")]),
        ),
        migrations.AddField(
            model_name="loanproduct", name="maturity_grace_days",
            field=models.PositiveIntegerField(default=0, help_text="Days after the maturity date before the action runs."),
        ),
        migrations.AddField(
            model_name="loanproduct", name="maturity_penalty_basis",
            field=models.CharField(default="percent", max_length=10,
                                   help_text="percent = % of the unpaid balance; fixed = an amount."),
        ),
        migrations.AddField(
            model_name="loanproduct", name="maturity_penalty_value",
            field=models.DecimalField(blank=True, decimal_places=3, max_digits=14, null=True,
                                      help_text="The penalty for 'Charge a penalty' actions: a % or an amount, per maturity_penalty_basis."),
        ),
        migrations.AddField(
            model_name="loanproduct", name="max_auto_rollovers",
            field=models.PositiveIntegerField(default=1, help_text="Automatic rollovers allowed in a row before the loan is flagged instead (0 = no limit)."),
        ),
        migrations.AddField(
            model_name="loanapplication", name="maturity_action",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="loanapplication", name="maturity_actioned_on",
            field=models.DateField(blank=True, null=True, help_text="When the at-maturity action ran (it runs once per loan)."),
        ),
    ]
