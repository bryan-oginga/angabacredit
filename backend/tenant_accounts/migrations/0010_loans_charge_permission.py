from django.db import migrations


def grant(apps, schema_editor):
    """New loans action "charge" (add penalties & fees by hand): branch managers get it by default."""
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.filter(role="branch_manager"):
        perms = dict(user.permissions or {})
        loans = list(perms.get("loans") or [])
        if "charge" in loans:
            continue
        perms["loans"] = loans + ["charge"]
        user.permissions = perms
        user.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0009_group_lending_permissions"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
