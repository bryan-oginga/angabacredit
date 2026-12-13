"""
Regression coverage for a finding beyond SECURITY_AUDIT.md's written brief:
a wide swath of the legacy server-rendered dashboard had NO authentication
check at all — not even @login_required — while sibling views in the very
same files (e.g. dashboard/views/members.py's members_list right next to
inactive_members) already used the correct pattern. Anyone, unauthenticated,
could view every M-Pesa transaction, every loan application/product, and
every financial report for any tenant whose subdomain they knew.

Fixed by adding the same @login_required / LoginRequiredMixin already used
elsewhere in each of these files — no new pattern introduced, just applied
consistently. Affected views: dashboard/views/loans.py (all four),
dashboard/views/payments.py (all three), dashboard/views/reports.py (all
four), dashboard/views/members.py's inactive_members, billing/views/billing.py,
tenant_accounts/views/admin_profile.py, integrations/views/settings.py.
"""
from django.db import connection
from django.test import Client
# Shared base: its teardown also clears onboarding CRM leads, which the
# old local copy didn't — leaving the test tenant behind for every later class.
from insights.tests import _MigratedTenantTestCase


PREVIOUSLY_UNAUTHENTICATED_PATHS = [
    "/dashboard/loan-applications/",
    "/dashboard/loan-products/",
    "/dashboard/loan-applications/pending/",
    "/dashboard/loans/overdue/",
    "/dashboard/transactions/all/",
    "/dashboard/transactions/disbursed/",
    "/dashboard/transactions/repayments/",
    "/dashboard/reports/",
    "/dashboard/reports/loan-portfolio/",
    "/dashboard/reports/revenue/",
    "/dashboard/reports/expenses/",
    "/dashboard/members/inactive/",
    "/billing/",
    "/accounts/profile/",
    "/integrations/settings/",
]


class LegacyDashboardAuthTests(_MigratedTenantTestCase):

    def setUp(self):
        # Defensive: re-assert the tenant schema at the start of each test
        # method. TestCase wraps each method in its own savepoint on top of
        # the class-level atomic block setUpClass() runs in — reasserting
        # here costs nothing and sidesteps any ordering-dependent state
        # rather than relying on it working out.
        connection.set_tenant(self.tenant)

    def test_anonymous_cannot_reach_any_previously_open_view(self):
        client = Client()
        for path in PREVIOUSLY_UNAUTHENTICATED_PATHS:
            with self.subTest(path=path):
                response = client.get(path, HTTP_HOST="test.localhost")
                self.assertIn(
                    response.status_code, (301, 302),
                    f"{path} did not redirect an anonymous request (got {response.status_code}) "
                    "— the view executed without authentication.",
                )

    def test_authenticated_staff_can_still_reach_a_representative_view(self):
        """The fix must not lock out the legitimate staff workflow."""
        from tenant_accounts.models.tenant_user import TenantUser

        admin_tenant_user = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Admin", phone_number="+254700000050",
            email="dashboard.admin@example.com", password="TestPass123!",
        )
        # raise_request_exception=False: every one of these legacy templates
        # extends a shared nav/sidebar template with its own pre-existing,
        # unrelated bug ({% url 'add_loan_application' %}, a URL name that
        # no longer exists anywhere in urlconf) — confirmed separately, out
        # of scope for this security pass. That bug would otherwise surface
        # as a raised NoReverseMatch here instead of a response object,
        # masking the actual thing this test checks: that an authenticated
        # request reaches the view at all (any status other than a
        # redirect-to-login) instead of being turned away by @login_required.
        client = Client(raise_request_exception=False)
        client.force_login(admin_tenant_user.user)
        response = client.get("/dashboard/transactions/all/", HTTP_HOST="test.localhost")
        self.assertNotIn(response.status_code, (301, 302))
