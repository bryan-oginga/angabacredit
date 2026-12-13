from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0041_loanapplication_extra_fees"),
    ]

    operations = [
        migrations.AddField(model_name="loancollateral", name="latitude",
                            field=models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)),
        migrations.AddField(model_name="loancollateral", name="longitude",
                            field=models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)),
    ]
