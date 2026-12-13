from django.db import migrations


def split(apps, schema_editor):
    """Reconciliation left the accounting module: carry each grant across."""
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.exclude(permissions={}):
        perms = dict(user.permissions or {})
        accounting = list(perms.get("accounting") or [])
        if not accounting:
            continue
        recon = []
        if "view" in accounting:
            recon.append("view")
        if "reconcile" in accounting:
            recon.append("reconcile")
            accounting.remove("reconcile")
        if not recon:
            continue
        perms["reconciliation"] = sorted(set(perms.get("reconciliation", []) + recon))
        if accounting:
            perms["accounting"] = accounting
        else:
            perms.pop("accounting", None)
        user.permissions = perms
        user.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0007_alter_tenantuser_role"),
    ]

    operations = [
        migrations.RunPython(split, migrations.RunPython.noop),
    ]
