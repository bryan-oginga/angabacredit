from django.db import migrations


def grant(apps, schema_editor):
    """
    New members action "registration_fee" (receive registration fees). It used
    to come with "change", so everyone who can edit clients keeps it; an admin
    can then take it away from all but the teller.
    """
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.exclude(role__in=("member", "business_admin")):
        perms = dict(user.permissions or {})
        members = list(perms.get("members") or [])
        if "change" not in members or "registration_fee" in members:
            continue
        perms["members"] = members + ["registration_fee"]
        user.permissions = perms
        user.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0014_per_report_permissions"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
