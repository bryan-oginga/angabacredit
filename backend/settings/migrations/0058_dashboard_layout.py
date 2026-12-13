from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0057_commission_targets'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='dashboard_portfolio_cards',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='governancesettings',
            name='dashboard_recent_transactions',
            field=models.BooleanField(default=True),
        ),
    ]
