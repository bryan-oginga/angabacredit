import uuid

from django.db import migrations

ROLE_TITLES = {
    "business_admin": "Business Admin",
    "branch_manager": "Branch Manager",
    "loan_officer": "Loan Officer",
    "auditor": "Auditor",
    "investor": "Investor",
}


def backfill(apps, schema_editor):
    """
    Every staff-role user gets a Staff profile. The founding business admin
    (onboarding.tasks.create_business_admin) was created as a bare TenantUser,
    so they were missing from the Staff list and the Admins count, and could
    not be viewed or edited from Staff Management.
    """
    TenantUser = apps.get_model("tenant_accounts", "TenantUser")
    Staff = apps.get_model("staff", "Staff")
    missing = TenantUser.objects.exclude(role="member").filter(staff_profile__isnull=True)
    for tu in missing:
        Staff.objects.create(
            tenant_user=tu,
            employee_id=f"EMP-{uuid.uuid4().hex[:6].upper()}",
            job_title=ROLE_TITLES.get(tu.role, "Staff"),
        )


class Migration(migrations.Migration):

    dependencies = [
        ("staff", "0002_monthlycollectiontarget"),
        ("tenant_accounts", "0005_tenantuser_otp_login_enabled"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
