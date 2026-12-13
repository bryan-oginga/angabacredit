from django.db import migrations, models


# Frozen copy of role_policy.ROLE_PERMISSION_DEFAULTS at the time of this
# migration — migrations must not import live code that can change later.
ROLE_DEFAULTS = {
    "branch_manager": {
        "members": ["view", "add", "change", "activate", "deactivate"],
        "loans": ["view", "add", "change", "approve", "reject", "repay"],
        "loan_products": ["view"],
        "finance": ["view_repayments", "view_disbursements", "view_all"],
        "collection_sheets": ["view", "remind"],
        "accounting": ["view", "reconcile"],
        "reports": ["view"],
        "documents": ["view"],
    },
    "loan_officer": {
        "members": ["view", "add", "change"],
        "loans": ["view", "add", "change", "repay"],
        "loan_products": ["view"],
        "finance": ["view_repayments"],
        "collection_sheets": ["view", "remind"],
        "documents": ["view"],
    },
    "auditor": {
        "members": ["view"],
        "loans": ["view"],
        "loan_products": ["view"],
        "finance": ["view_repayments", "view_disbursements", "view_all"],
        "collection_sheets": ["view"],
        "accounting": ["view"],
        "reports": ["view"],
        "documents": ["view"],
        "tenantaudit": ["view"],
    },
    "investor": {
        "reports": ["view"],
        "insights": ["view"],
    },
}

# Modules the old allowed_apps × allowed_actions cross-product actually
# enforced — a staff member's customisations there are carried over as-is.
MEMBER_ACTIONS = ["view", "add", "change", "delete", "activate", "deactivate"]
LOAN_ACTIONS = ["view", "add", "change", "delete", "approve", "reject", "disburse"]


def backfill(apps, schema_editor):
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for tu in TenantUser.objects.exclude(role__in=["member", "business_admin"]):
        perms = {k: list(v) for k, v in ROLE_DEFAULTS.get(tu.role, {}).items()}
        granted_apps = set(tu.allowed_apps or [])
        granted_actions = set(tu.allowed_actions or [])

        members = [a for a in MEMBER_ACTIONS if "members" in granted_apps and a in granted_actions]
        loans = [a for a in LOAN_ACTIONS if "loans" in granted_apps and a in granted_actions]
        if "change" in loans:
            loans.append("repay")  # manual repayment used to need loans.change
        for key, actions in (("members", members), ("loans", loans)):
            if actions:
                perms[key] = actions
            else:
                perms.pop(key, None)

        tu.permissions = perms
        tu.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0005_tenantuser_otp_login_enabled"),
    ]

    operations = [
        migrations.AddField(
            model_name="tenantuser",
            name="permissions",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
