from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0017_financialsettings_default_legal_fee_rate_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='NotificationEventPreference',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('event_key', models.SlugField(max_length=64, unique=True)),
                ('email_enabled', models.BooleanField(default=True)),
                ('sms_enabled', models.BooleanField(default=True)),
                ('use_custom_email', models.BooleanField(default=False)),
                ('custom_email_subject', models.CharField(blank=True, max_length=200)),
                ('custom_email_body', models.TextField(blank=True, help_text='Django template syntax, e.g. {{ first_name }}. Rendered as the email body.')),
                ('use_custom_sms', models.BooleanField(default=False)),
                ('custom_sms_body', models.CharField(blank=True, max_length=480)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Notification Event Preference',
                'verbose_name_plural': 'Notification Event Preferences',
            },
        ),
    ]
