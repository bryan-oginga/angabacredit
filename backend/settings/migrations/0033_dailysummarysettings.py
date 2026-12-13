from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0032_commission_settings"),
    ]

    operations = [
        migrations.CreateModel(
            name="DailySummarySettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False)),
                ("recipients", models.TextField(blank=True, default="", help_text="Email addresses, one per line or comma-separated.")),
                ("send_hour", models.PositiveSmallIntegerField(default=7, help_text="Local hour to send (0-23).")),
                ("last_sent_on", models.DateField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
