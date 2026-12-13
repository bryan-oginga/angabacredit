from django.db import migrations

# Frozen copy of ROLE_PERMISSION_DEFAULTS["groups"] when the module was added.
GROUPS_DEFAULTS = {
    "branch_manager": ["view", "add", "change", "collect", "withdraw"],
    "loan_officer": ["view", "add", "change", "collect"],
    "auditor": ["view"],
}


def grant(apps, schema_editor):
    """New "groups" module: give existing staff their role's default grants."""
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.filter(role__in=list(GROUPS_DEFAULTS)):
        perms = dict(user.permissions or {})
        if "groups" in perms:
            continue
        perms["groups"] = list(GROUPS_DEFAULTS[user.role])
        user.permissions = perms
        user.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0008_split_reconciliation_permissions"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
