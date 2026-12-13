"""
Regression coverage for SECURITY_AUDIT.md Critical #2: AssignScoreView and
AssignLoanLimitView were gated only by IsAuthenticated + a fail-open
subscription-feature check — any authenticated tenant user (including a
member-role borrower) could POST any member_id and directly overwrite that
member's credit_score/credit_decision/loan_limit. Fixed by requiring the
`members.can_edit_member_financials` permission, which only business_admin/
branch_manager roles hold (tenant_accounts/policy/role_policy.py).

These tests actually exercise the DRF views end-to-end (real JWT, real
TenantJWTAuthentication/APITenantMiddleware path) rather than just asserting
on the permission class in isolation, per EXECUTION_PLAYBOOK.md's instruction
to attempt the exploit, not just review the diff.
"""
from decimal import Decimal

from django.db import connection
from django.test import Client
from django_tenants.test.cases import TenantTestCase
from rest_framework_simplejwt.tokens import RefreshToken

from insights.models import FinancialAnalysis


class _MigratedTenantTestCase(TenantTestCase):
    """See loans/tests/test_loan_calculations.py for why this is needed —
    clients.Client has auto_create_schema=False, so the base TenantTestCase
    never actually creates/migrates the 'test' schema's tables."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant.create_schema(check_if_exists=True, verbosity=cls.get_verbosity())
        connection.set_tenant(cls.tenant)

    @classmethod
    def tearDownClass(cls):
        connection.set_schema_to_public()
        try:
            cls.domain.delete()
        except Exception:
            pass
        # Onboarding signals attach a CRM lead (+ events) to the tenant;
        # clear them via the ORM so the raw client DELETE below isn't blocked.
        from leads.models import Lead
        Lead.objects.filter(client_id=cls.tenant.pk).delete()
        with connection.cursor() as cursor:
            cursor.execute(f'DROP SCHEMA IF EXISTS "{cls.tenant.schema_name}" CASCADE')
            cursor.execute('DELETE FROM clients_clientprofile WHERE client_id = %s', [cls.tenant.pk])
            cursor.execute('DELETE FROM clients_client WHERE id = %s', [cls.tenant.pk])
        cls.remove_allowed_test_domain()


class AssignScoreAndLoanLimitPermissionTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.schema = connection.schema_name

        # The attacker: an ordinary member-role borrower.
        self.member_tenant_user = TenantUser.objects.create_member(
            first_name="Borrower", last_name="Self", phone_number="+254700000010",
        )
        self.member = Member.objects.create(
            tenant_user=self.member_tenant_user,
            credit_score=10,
            loan_limit=Decimal("5000.00"),
            is_activated=True,
        )
        # A real logged-in member has WEB access enabled — TenantJWTAuthentication
        # rejects the token outright (401) otherwise, which would mask whether
        # the permission fix (403) is actually what's stopping the exploit.
        from members.models.member_access_channel import MemberAccessChannel, AccessChannel
        MemberAccessChannel.objects.create(
            member=self.member, channel=AccessChannel.WEB, is_enabled=True,
        )

        # A legitimate staff user, for the "fix doesn't break real usage" half.
        self.admin_tenant_user = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Admin", phone_number="+254700000011",
            email="staff.admin@example.com", password="TestPass123!",
        )

        self.analysis = FinancialAnalysis.objects.create(
            credit_score=999, decision="approved",
        )

    def _bearer_token_for(self, tenant_user):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _post(self, path, tenant_user, payload):
        client = Client()
        token = self._bearer_token_for(tenant_user)
        return client.post(
            path,
            data=payload,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost",  # matches APITenantMiddleware.LOCAL_DOMAINS → reads X-Tenant header
        )

    def test_member_cannot_self_assign_credit_score(self):
        """The exploit from the audit: a member-role token assigning a score to their own member_id."""
        response = self._post(
            f"/api/v1/insights/financial/{self.analysis.id}/assign/",
            self.member_tenant_user,
            {"member_id": self.member.id},
        )
        self.assertEqual(response.status_code, 403)

        self.member.refresh_from_db()
        self.assertEqual(self.member.credit_score, 10)  # unchanged

    def test_member_cannot_self_assign_loan_limit(self):
        """The exploit from the audit: a member-role token inflating their own loan_limit."""
        response = self._post(
            f"/api/v1/insights/financial/{self.analysis.id}/assign-loan-limit/",
            self.member_tenant_user,
            {"member_id": self.member.id, "loan_limit": 10000000},
        )
        self.assertEqual(response.status_code, 403)

        self.member.refresh_from_db()
        self.assertEqual(self.member.loan_limit, Decimal("5000.00"))  # unchanged

    def test_business_admin_can_still_assign_score_and_limit(self):
        """The fix must not lock out the legitimate staff workflow."""
        score_response = self._post(
            f"/api/v1/insights/financial/{self.analysis.id}/assign/",
            self.admin_tenant_user,
            {"member_id": self.member.id},
        )
        self.assertEqual(score_response.status_code, 200)

        limit_response = self._post(
            f"/api/v1/insights/financial/{self.analysis.id}/assign-loan-limit/",
            self.admin_tenant_user,
            {"member_id": self.member.id, "loan_limit": 20000},
        )
        self.assertEqual(limit_response.status_code, 200)

        self.member.refresh_from_db()
        self.assertEqual(self.member.credit_score, 999)
        self.assertEqual(self.member.loan_limit, Decimal("20000.00"))
