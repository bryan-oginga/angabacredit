import encrypted_model_fields.fields
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('integrations', '0008_kopokopo_account_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='ussdproviderconfig',
            name='sandbox_callback_secret',
            field=encrypted_model_fields.fields.EncryptedCharField(blank=True, help_text='Optional sandbox/test secret, also accepted in the Authentication header.'),
        ),
    ]
