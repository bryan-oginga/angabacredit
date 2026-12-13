"""
Organization codes become 6-digit numbers (see Client._generate_organization_code).
Existing 3-character hex codes are reissued: before the mobile app's sign-up
(the only place clients type the code) nothing depended on them — they were
only shown in the platform admin.
"""
import secrets

from django.db import migrations


def reissue_codes(apps, schema_editor):
    Client = apps.get_model("clients", "Client")
    used = set(Client.objects.exclude(organization_code=None).values_list("organization_code", flat=True))
    for client in Client.objects.all():
        code = client.organization_code or ""
        if code.isdigit() and len(code) == 6 and code[0] != "0":
            continue
        while True:
            new = str(secrets.randbelow(900_000) + 100_000)
            if new not in used:
                break
        used.add(new)
        Client.objects.filter(pk=client.pk).update(organization_code=new)


class Migration(migrations.Migration):

    dependencies = [
        ("clients", "0009_alter_client_plan_slug"),
    ]

    operations = [
        migrations.RunPython(reissue_codes, migrations.RunPython.noop),
    ]
