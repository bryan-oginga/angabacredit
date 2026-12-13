import encrypted_model_fields.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('integrations', '0005_tenantkcbbuniaccesstoken_tenantkcbbuniconfig'),
    ]

    operations = [
        migrations.AddField(
            model_name='ussdproviderconfig',
            name='provider',
            field=models.CharField(
                choices=[('brilio', 'Brilio Technologies'), ('africastalking', "Africa's Talking"), ('other', 'Other provider')],
                default='africastalking',
                help_text='Which USSD gateway relays sessions to us.',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='ussdproviderconfig',
            name='callback_secret',
            field=encrypted_model_fields.fields.EncryptedCharField(
                blank=True,
                help_text='Shared secret the gateway sends in the Authentication header.',
            ),
        ),
        migrations.AddField(
            model_name='ussdproviderconfig',
            name='allowed_ips',
            field=models.JSONField(
                blank=True,
                default=list,
                help_text='IPs / CIDR ranges allowed to call the callback URL. Empty = any.',
            ),
        ),
        migrations.AlterField(
            model_name='ussdproviderconfig',
            name='api_username',
            field=models.CharField(
                blank=True,
                help_text="The username from the Africa's Talking dashboard.",
                max_length=100,
            ),
        ),
        migrations.AlterField(
            model_name='ussdproviderconfig',
            name='api_key',
            field=encrypted_model_fields.fields.EncryptedCharField(
                blank=True,
                help_text='The production API key (will be encrypted).',
            ),
        ),
    ]
