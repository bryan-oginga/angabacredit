from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0014_financialsettings_membership_registration_fee'),
    ]

    operations = [
        migrations.RemoveField(model_name='financialsettings', name='dividends_enabled'),
        migrations.RemoveField(model_name='financialsettings', name='daily_dividend_rate'),
        migrations.RemoveField(model_name='financialsettings', name='annual_dividend_rate'),
        migrations.RemoveField(model_name='notificationpreferences', name='notify_on_dividend'),
    ]
