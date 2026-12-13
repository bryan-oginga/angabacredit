import random
import string

from django.db import migrations


def backfill_referral_codes(apps, schema_editor):
    Client = apps.get_model("clients", "Client")
    for client in Client.objects.filter(referral_code__isnull=True):
        base = "".join(ch for ch in client.organization_name.upper() if ch.isalnum())[:8] or "SACCO"
        while True:
            code = f"{base}{''.join(random.choices(string.digits, k=4))}"
            if not Client.objects.filter(referral_code=code).exists():
                break
        client.referral_code = code
        client.save(update_fields=["referral_code"])


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0007_client_referral_code_client_referred_by'),
    ]

    operations = [
        migrations.RunPython(backfill_referral_codes, migrations.RunPython.noop),
    ]
