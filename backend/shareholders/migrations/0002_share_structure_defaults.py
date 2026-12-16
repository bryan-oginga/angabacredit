from decimal import Decimal

from django.db import migrations, models


def set_angaba_defaults(apps, schema_editor):
    """Fill in the share structure on a settings row still holding the old blank defaults."""
    ShareSettings = apps.get_model("shareholders", "ShareSettings")
    s = ShareSettings.objects.filter(pk=1).first()
    if s is None:
        return
    if not s.par_value:
        s.par_value = Decimal("210000.00")
    if s.authorised_shares is None:
        s.authorised_shares = 100
    s.save(update_fields=["par_value", "authorised_shares"])


class Migration(migrations.Migration):

    dependencies = [
        ("shareholders", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="sharesettings",
            name="min_purchase",
            field=models.PositiveIntegerField(
                default=5, help_text="Fewest shares that can be bought in one issue (0: no minimum)."),
        ),
        migrations.AlterField(
            model_name="sharesettings",
            name="par_value",
            field=models.DecimalField(
                decimal_places=2, default=Decimal("210000.00"), max_digits=14,
                help_text="Price of one share: the default when shares are issued."),
        ),
        migrations.AlterField(
            model_name="sharesettings",
            name="authorised_shares",
            field=models.PositiveBigIntegerField(
                blank=True, default=100, null=True,
                help_text="Total shares the company may issue (empty: no limit)."),
        ),
        migrations.RunPython(set_angaba_defaults, migrations.RunPython.noop),
    ]
