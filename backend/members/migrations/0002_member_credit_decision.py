from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("members", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="member",
            name="credit_decision",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
    ]
