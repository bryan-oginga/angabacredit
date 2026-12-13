"""
Regression coverage for the "business_admin should have all permissions"
gap the operator flagged: reports.api.views.repayment_report_view /
disbursement_report_view gate on request.user.has_perm(
"finance.view_repayment_reports" / "finance.view_disbursement_reports"),
but neither codename was ever declared as a real Django Permission
anywhere, nor listed in any ROLE_POLICY custom_perms — meaning
Permission.objects.filter(codename__in=...) in
TenantUserManager._assign_permissions could never find them, so both
report views were permanently 403-ing for every role, business_admin
included, no matter what the role policy said. Fixed by declaring both
on GeneralLedger.Meta.permissions and adding them to the same roles that
already get "loans.view_loan_reports" (business_admin, branch_manager,
loan_officer).

Also covers the fix to tenant_accounts/management/commands/sync_permissions.py
— it previously only compared allowed_apps/allowed_actions, so it would
report "already in sync" and silently skip re-granting Django permissions
for an existing staff account even when custom_perms changed (exactly the
gap that let this ship unnoticed for pre-existing accounts).
"""
from io import StringIO

from django.core.management import call_command
from django.db import connection

from insights.tests import _MigratedTenantTestCase


class BusinessAdminReportPermissionsTests(_MigratedTenantTestCase):

    def setUp(self):
        self.schema = connection.schema_name

    def test_fresh_business_admin_has_finance_report_permissions(self):
        from tenant_accounts.models.tenant_user import TenantUser

        admin = TenantUser.objects.create_business_admin(
            first_name="Report", last_name="Admin", phone_number="+254700000050",
            email="report.admin@example.com", password="TestPass123!",
        )
        self.assertTrue(admin.user.has_perm("finance.view_repayment_reports"))
        self.assertTrue(admin.user.has_perm("finance.view_disbursement_reports"))

    def test_fresh_branch_manager_and_loan_officer_also_get_them(self):
        from tenant_accounts.models.tenant_user import TenantUser

        branch_mgr = TenantUser.objects.create_branch_manager(
            first_name="Branch", last_name="Mgr", phone_number="+254700000051",
            email="branch.mgr@example.com", password="TestPass123!",
        )
        officer = TenantUser.objects.create_loan_officer(
            first_name="Loan", last_name="Officer", phone_number="+254700000052",
            email="loan.officer@example.com", password="TestPass123!",
        )
        for tenant_user in (branch_mgr, officer):
            self.assertTrue(tenant_user.user.has_perm("finance.view_repayment_reports"))
            self.assertTrue(tenant_user.user.has_perm("finance.view_disbursement_reports"))


class SyncPermissionsCommandTests(_MigratedTenantTestCase):
    """
    Reproduces the exact production scenario: an existing staff account
    provisioned before finance.view_repayment_reports/view_disbursement_reports
    existed, so it's missing those two Permission grants even though
    allowed_apps/allowed_actions already match ROLE_POLICY exactly.
    """

    def setUp(self):
        self.schema = connection.schema_name

    def test_sync_detects_and_fixes_missing_custom_perms_even_when_apps_and_actions_already_match(self):
        from django.contrib.auth.models import Permission
        from tenant_accounts.models.tenant_user import TenantUser

        admin = TenantUser.objects.create_business_admin(
            first_name="Stale", last_name="Admin", phone_number="+254700000053",
            email="stale.admin@example.com", password="TestPass123!",
        )
        # Simulate the pre-fix state: allowed_apps/allowed_actions already
        # match ROLE_POLICY (unaffected by this fix), but the two new
        # report permissions were never granted.
        stale_perm = Permission.objects.get(codename="view_repayment_reports")
        admin.user.user_permissions.remove(stale_perm)
        admin.user.user_permissions.remove(
            Permission.objects.get(codename="view_disbursement_reports")
        )
        self.assertFalse(admin.user.has_perm("finance.view_repayment_reports"))

        out = StringIO()
        call_command("sync_permissions", schema=self.schema, stdout=out)

        admin.refresh_from_db()
        admin.user.refresh_from_db()
        self.assertTrue(admin.user.has_perm("finance.view_repayment_reports"))
        self.assertTrue(admin.user.has_perm("finance.view_disbursement_reports"))
        self.assertIn("synced", out.getvalue())

    def test_sync_is_a_noop_when_everything_already_matches(self):
        from tenant_accounts.models.tenant_user import TenantUser

        TenantUser.objects.create_business_admin(
            first_name="Fresh", last_name="Admin", phone_number="+254700000054",
            email="fresh.admin@example.com", password="TestPass123!",
        )
        out = StringIO()
        call_command("sync_permissions", schema=self.schema, stdout=out)
        self.assertIn("already in sync", out.getvalue())
        self.assertNotIn("synced ✓", out.getvalue())


class ModulePermissionTests(_MigratedTenantTestCase):
    """
    TenantUser.permissions ({module: [actions]}) is what every can() check
    reads. Under the old allowed_apps × allowed_actions cross-product,
    granting "delete" on Clients also granted it on Loans — the main thing
    these guard against.
    """

    def _officer(self, phone="+254700000061"):
        from tenant_accounts.models.tenant_user import TenantUser
        return TenantUser.objects.create_loan_officer(
            first_name="Perm", last_name="Officer", phone_number=phone,
            email=f"perm.{phone[-3:]}@example.com", password="TestPass123!",
        )

    def _allowed(self, perm_cls, tenant_user, method="GET"):
        from types import SimpleNamespace
        request = SimpleNamespace(tenant_user=tenant_user, method=method, user=tenant_user.user)
        return perm_cls().has_permission(request, None)

    def test_new_staff_start_from_role_defaults(self):
        from tenant_accounts.policy.role_policy import ROLE_PERMISSION_DEFAULTS
        officer = self._officer()
        self.assertEqual(officer.permissions, ROLE_PERMISSION_DEFAULTS["loan_officer"])

    def test_actions_do_not_leak_across_modules(self):
        from tenant_accounts.permissions.base import can
        officer = self._officer()
        officer.permissions = {"members": ["view", "delete"], "loans": ["view"]}
        officer.save(update_fields=["permissions"])

        self.assertTrue(self._allowed(can("members", "delete"), officer))
        self.assertFalse(self._allowed(can("loans", "delete"), officer))

    def test_method_mapping_and_newly_enforced_modules(self):
        from tenant_accounts.permissions.base import can
        officer = self._officer()
        expenses = can("expenses", GET="view", POST="add")
        self.assertFalse(self._allowed(can("reports", "arrears"), officer))
        self.assertFalse(self._allowed(expenses, officer))

        officer.permissions = {"reports": ["arrears"], "expenses": ["view"]}
        officer.save(update_fields=["permissions"])
        self.assertTrue(self._allowed(can("reports", "arrears"), officer))
        self.assertFalse(self._allowed(can("reports", "par"), officer))   # one report doesn't open the others
        self.assertTrue(self._allowed(expenses, officer, "GET"))
        self.assertFalse(self._allowed(expenses, officer, "POST"))

    def test_business_admin_always_allowed(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from tenant_accounts.permissions.base import can
        admin = TenantUser.objects.create_business_admin(
            first_name="Perm", last_name="Admin", phone_number="+254700000062",
            email="perm.admin@example.com", password="TestPass123!",
        )
        admin.permissions = {}
        admin.save(update_fields=["permissions"])
        self.assertTrue(self._allowed(can("loans", "write_off"), admin))

    def test_clean_permissions_rejects_unknown_and_orders(self):
        from tenant_accounts.policy.role_policy import clean_permissions
        self.assertEqual(
            clean_permissions({"loans": ["approve", "view"], "reports": []}),
            {"loans": ["view", "approve"]},
        )
        with self.assertRaises(ValueError):
            clean_permissions({"loans": ["fly"]})
        with self.assertRaises(ValueError):
            clean_permissions({"not_a_module": ["view"]})
