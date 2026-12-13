"""
Reports became one permission per report (role_policy.REPORT_ACTIONS). Anyone
who held the old single "reports.view" keeps every report, so nobody loses
access on deploy; admins then untick what each person shouldn't see.
"""
from django.db import migrations

# Frozen copy of role_policy.REPORT_KEYS at the time of this migration.
REPORT_KEYS = [
    "overview", "executive", "loan_book", "closed_loans", "collections", "arrears", "par", "borrowers",
    "disbursements", "collection_rate", "mpesa_repayments", "inactive_customers", "outstanding_balance",
    "disbursed_summary", "income_per_officer", "income_statement", "expected_income", "branches",
    "loan_products", "loan_officers", "fees", "written_off", "sold_collateral", "daily", "monthly", "cbk",
    "profit_and_loss", "export",
]


def split_reports(apps, schema_editor):
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.exclude(role="member"):
        perms = dict(user.permissions or {})
        reports = list(perms.get("reports") or [])
        if "view" not in reports:
            continue
        perms["reports"] = REPORT_KEYS[:]
        user.permissions = perms
        user.save(update_fields=["permissions"])


def merge_reports(apps, schema_editor):
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    for user in TenantUser.objects.exclude(role="member"):
        perms = dict(user.permissions or {})
        if perms.get("reports"):
            perms["reports"] = ["view"]
            user.permissions = perms
            user.save(update_fields=["permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant_accounts", "0013_pin_login"),
    ]

    operations = [
        migrations.RunPython(split_reports, merge_reports),
    ]
