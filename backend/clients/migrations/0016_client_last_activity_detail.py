from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0015_client_mpesa_callback_token'),
    ]

    operations = [
        migrations.AddField(
            model_name='client',
            name='last_activity_actor',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.AddField(
            model_name='client',
            name='last_activity_channel',
            field=models.CharField(blank=True, default='', max_length=10),
        ),
        migrations.AddField(
            model_name='client',
            name='last_activity_user',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='client',
            name='last_activity_blocked',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='client',
            name='activity_breakdown',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
