from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0012_client_feature_overrides'),
    ]

    operations = [
        migrations.AlterField(
            model_name='client',
            name='mobile_app_enabled',
            field=models.BooleanField(default=True, help_text="Allow this institution's clients and staff to use the LendPoint mobile app."),
        ),
    ]
