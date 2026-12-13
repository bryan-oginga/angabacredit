# loans/tests/test_maker_checker.py
"""
Regression coverage for SECURITY_AUDIT.md Critical #3: nothing stopped one
business_admin session from approving a loan and then disbursing it
themselves — a single compromised staff credential was sufficient to move
real money out. Fixed by recording LoanApplication.approved_by at approval
time and rejecting disburse() when the acting user matches it.

DELIBERATE, DOCUMENTED EXCEPTION (product decision, confirmed explicitly
after being shown this exact audit finding): business_admin is now exempt
from this check — LoanDisbursementService.disburse() skips the block
whenever disbursed_by.role == "business_admin", regardless of tenant staff
headcount. Since business_admin is the only role with "disburse" in its
default ROLE_POLICY actions, this means, for the out-of-the-box role
policy, Critical #3's exact scenario (one business_admin session approving
then disbursing) is INTENTIONALLY re-permitted. The check still protects
any other role that is later granted "disburse" via a per-staff custom
permission override (see test_non_admin_with_disburse_override_still_blocked
below) — it is not dead code, just no longer covers business_admin.

Exercises the real DRF views end-to-end (real JWT, real
TenantJWTAuthentication/APITenantMiddleware path, manual disbursement so no
Celery/B2C dependency), per EXECUTION_PLAYBOOK.md's instruction to attempt
the exploit, not just review the diff.
"""
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from insights.tests import _MigratedTenantTestCase


class MakerCheckerDisbursementTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.schema = connection.schema_name

        self.admin_one = TenantUser.objects.create_business_admin(
            first_name="Admin", last_name="One", phone_number="+254700000020",
            email="admin.one@example.com", password="TestPass123!",
        )
        self.admin_two = TenantUser.objects.create_business_admin(
            first_name="Admin", last_name="Two", phone_number="+254700000021",
            email="admin.two@example.com", password="TestPass123!",
        )

        member_tenant_user = TenantUser.objects.create_member(
            first_name="Borrower", last_name="Test", phone_number="+254700000022",
        )
        self.member = Member.objects.create(
            tenant_user=member_tenant_user,
            credit_score=90,
            loan_limit=Decimal("1000000.00"),
            is_activated=True,
        )

        self.product = LoanProduct.objects.create(
            name="Test Product",
            interest_rate=Decimal("20.00"),
            loan_duration=28,
            installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"),
            min_amount=Decimal("1000"),
            minimum_credit_score=0,
            legal_fee_rate=Decimal("0.00"),
        )

    def _loan(self):
        return LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )

    def _token_for(self, tenant_user):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _call(self, method, path, tenant_user, payload=None):
        client = Client()
        token = self._token_for(tenant_user)
        return getattr(client, method)(
            path,
            data=payload or {},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost",
            # Matches how nginx really talks to Django in prod
            # (SECURE_PROXY_SSL_HEADER) — needed so this passes under prod
            # settings too, where SECURE_SSL_REDIRECT would otherwise 301
            # a plain-HTTP test request before it ever reaches the view.
            HTTP_X_FORWARDED_PROTO="https",
        )

    def _approve(self, loan, tenant_user):
        return self._call("patch", f"/api/v1/loans/loan-applications/{loan.pk}/approve/", tenant_user)

    def _disburse(self, loan, tenant_user):
        return self._call(
            "patch", f"/api/v1/loans/loan-applications/{loan.pk}/disburse/", tenant_user,
            {"disbursement_method": "manual"},
        )

    def test_business_admin_can_approve_and_disburse_alone(self):
        """
        Deliberate exception to the audit's exploit scenario: a business_admin
        approving then disbursing the same loan solo is now explicitly allowed
        (see module docstring). This replaces the old
        test_same_admin_cannot_approve_and_disburse_alone, which asserted the
        opposite — that assertion is no longer the intended behavior.
        """
        loan = self._loan()

        approve_response = self._approve(loan, self.admin_one)
        self.assertEqual(approve_response.status_code, 200)

        loan.refresh_from_db()
        self.assertEqual(loan.approved_by_id, self.admin_one.id)

        disburse_response = self._disburse(loan, self.admin_one)
        self.assertEqual(disburse_response.status_code, 200)

        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_different_admin_can_disburse_after_approval(self):
        """The fix must not block the legitimate two-person workflow."""
        loan = self._loan()

        approve_response = self._approve(loan, self.admin_one)
        self.assertEqual(approve_response.status_code, 200)

        disburse_response = self._disburse(loan, self.admin_two)
        self.assertEqual(disburse_response.status_code, 200)

        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_non_admin_with_disburse_override_still_blocked(self):
        """
        The business_admin exemption is role-specific, not a blanket removal
        of the check. A staff member on any other role who has been granted
        "disburse" via a per-staff custom permission override (the granular
        TenantUser.permissions — see StaffAddSerializer/StaffUpdateSerializer)
        is still bound by the maker-checker split.
        """
        from tenant_accounts.models.tenant_user import TenantUser

        branch_manager = TenantUser.objects.create_branch_manager(
            first_name="Branch", last_name="Mgr", phone_number="+254700000050",
            email="branch.mgr@example.com", password="TestPass123!",
        )
        # branch_manager's role defaults have no loans "disburse" action —
        # simulate a business_admin having granted it per staff member.
        branch_manager.permissions["loans"] = branch_manager.permissions.get("loans", []) + ["disburse"]
        branch_manager.save(update_fields=["permissions"])

        loan = self._loan()
        approve_response = self._approve(loan, branch_manager)
        self.assertEqual(approve_response.status_code, 200)

        disburse_response = self._disburse(loan, branch_manager)
        self.assertEqual(disburse_response.status_code, 400)
        self.assertIn("same staff member", disburse_response.json()["detail"])

        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.APPROVED)  # never disbursed


class SoloOperatorMakerCheckerExemptionTests(_MigratedTenantTestCase):
    """
    Regression coverage for the live outage the maker-checker fix caused on
    the "sycamore" production tenant: a tenant whose only staff account is
    one business_admin could never disburse anything at all, since no
    second user could ever satisfy the split. Fixed by
    LoanDisbursementService._has_second_eligible_approver — the check is
    skipped when no other active, non-member staff account exists.

    NOTE: since business_admin is now unconditionally exempt from the
    maker-checker check (see test_maker_checker.py module docstring), every
    test below now passes for that reason alone, independent of staff
    headcount — _has_second_eligible_approver is never even reached for a
    business_admin actor. These tests are kept because they still document
    real, load-bearing behavior (a solo tenant must be able to disburse at
    all), and because _has_second_eligible_approver remains the deciding
    factor for any non-business_admin role with a custom disburse override.
    """

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.schema = connection.schema_name

        # Only staff account on this tenant — mirrors sycamore's real setup.
        self.sole_admin = TenantUser.objects.create_business_admin(
            first_name="Solo", last_name="Admin", phone_number="+254700000040",
            email="solo.admin@example.com", password="TestPass123!",
        )

        member_tenant_user = TenantUser.objects.create_member(
            first_name="Borrower", last_name="Solo", phone_number="+254700000041",
        )
        self.member = Member.objects.create(
            tenant_user=member_tenant_user,
            credit_score=90,
            loan_limit=Decimal("1000000.00"),
            is_activated=True,
        )
        self.product = LoanProduct.objects.create(
            name="Test Product", interest_rate=Decimal("20.00"),
            loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"), min_amount=Decimal("1000"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"),
        )

    def _token_for(self, tenant_user):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _call(self, method, path, tenant_user, payload=None):
        client = Client()
        token = self._token_for(tenant_user)
        return getattr(client, method)(
            path, data=payload or {}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
            # Matches how nginx really talks to Django in prod
            # (SECURE_PROXY_SSL_HEADER) — needed so this passes under prod
            # settings too, where SECURE_SSL_REDIRECT would otherwise 301
            # a plain-HTTP test request before it ever reaches the view.
            HTTP_X_FORWARDED_PROTO="https",
        )

    def test_sole_staff_member_can_approve_and_disburse_their_own_loan(self):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )

        approve_response = self._call(
            "patch", f"/api/v1/loans/loan-applications/{loan.pk}/approve/", self.sole_admin,
        )
        self.assertEqual(approve_response.status_code, 200)

        disburse_response = self._call(
            "patch", f"/api/v1/loans/loan-applications/{loan.pk}/disburse/", self.sole_admin,
            {"disbursement_method": "manual"},
        )
        self.assertEqual(disburse_response.status_code, 200)

        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_second_staff_member_no_longer_forces_the_split_for_business_admin(self):
        """
        Previously (before the business_admin exemption), adding a second
        staff account would restore the full maker-checker requirement for
        the sole admin, since _has_second_eligible_approver would then find
        someone else who could satisfy the split. That's no longer true for
        business_admin specifically — the role exemption applies regardless
        of headcount, so this now succeeds even with a second admin present.
        Renamed from test_exemption_stops_applying_once_a_second_active_staff_member_exists,
        which asserted the pre-exemption 400.
        """
        from tenant_accounts.models.tenant_user import TenantUser

        TenantUser.objects.create_business_admin(
            first_name="Second", last_name="Admin", phone_number="+254700000042",
            email="second.admin@example.com", password="TestPass123!",
        )

        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )
        self._call("patch", f"/api/v1/loans/loan-applications/{loan.pk}/approve/", self.sole_admin)

        disburse_response = self._call(
            "patch", f"/api/v1/loans/loan-applications/{loan.pk}/disburse/", self.sole_admin,
            {"disbursement_method": "manual"},
        )
        self.assertEqual(disburse_response.status_code, 200)

        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_inactive_second_staff_member_does_not_count_toward_exemption(self):
        """A disabled/offboarded staff account isn't a real second approver —
        must not silently re-enable the block for an effectively-solo tenant."""
        from tenant_accounts.models.tenant_user import TenantUser

        departed = TenantUser.objects.create_business_admin(
            first_name="Departed", last_name="Admin", phone_number="+254700000043",
            email="departed.admin@example.com", password="TestPass123!",
        )
        departed.is_active = False
        departed.save(update_fields=["is_active"])

        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )
        self._call("patch", f"/api/v1/loans/loan-applications/{loan.pk}/approve/", self.sole_admin)

        disburse_response = self._call(
            "patch", f"/api/v1/loans/loan-applications/{loan.pk}/disburse/", self.sole_admin,
            {"disbursement_method": "manual"},
        )
        self.assertEqual(disburse_response.status_code, 200)


class DailyDisbursementCapTests(_MigratedTenantTestCase):
    """
    Regression coverage for SECURITY_AUDIT.md Critical #4: no per-tenant
    daily aggregate disbursement cap existed anywhere in application code.
    Fixed with an opt-in GovernanceSettings.daily_disbursement_cap, enforced
    inside LoanDisbursementService.disburse()'s locked transaction.
    """

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.schema = connection.schema_name

        # Two distinct admins — approve/disburse must not share an actor,
        # per the maker-checker fix, so the cap check itself is exercised
        # in isolation rather than being masked by that unrelated block.
        self.approver = TenantUser.objects.create_business_admin(
            first_name="Admin", last_name="Approver", phone_number="+254700000030",
            email="admin.approver@example.com", password="TestPass123!",
        )
        self.disburser = TenantUser.objects.create_business_admin(
            first_name="Admin", last_name="Disburser", phone_number="+254700000032",
            email="admin.disburser@example.com", password="TestPass123!",
        )
        member_tenant_user = TenantUser.objects.create_member(
            first_name="Borrower", last_name="Cap", phone_number="+254700000031",
        )
        self.member = Member.objects.create(
            tenant_user=member_tenant_user,
            credit_score=90,
            loan_limit=Decimal("1000000.00"),
            is_activated=True,
        )
        self.product = LoanProduct.objects.create(
            name="Test Product", interest_rate=Decimal("20.00"),
            loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"), min_amount=Decimal("1000"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"),
            # This test disburses two loans to the same member on the same
            # day (to cross the cap) — irrelevant to the multi-active-loan
            # policy this toggle guards, so opt out of that unrelated check.
            allow_multiple_active_loans=True,
        )

    def _token_for(self, tenant_user):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _approve_and_disburse(self, principal):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal(principal),
        )
        client = Client()
        client.patch(
            f"/api/v1/loans/loan-applications/{loan.pk}/approve/", data={}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self._token_for(self.approver)}",
            HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
            HTTP_X_FORWARDED_PROTO="https",
        )
        response = client.patch(
            f"/api/v1/loans/loan-applications/{loan.pk}/disburse/",
            data={"disbursement_method": "manual"}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self._token_for(self.disburser)}",
            HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
            HTTP_X_FORWARDED_PROTO="https",
        )
        return loan, response

    def test_disbursement_blocked_once_cap_exceeded(self):
        from settings.models.governance_settings import GovernanceSettings
        # Two loans to the same member on one day (to cross the cap) — allow
        # concurrent loans org-wide so that unrelated policy doesn't block loan 2.
        GovernanceSettings.objects.get_or_create(
            id=1, defaults={"daily_disbursement_cap": Decimal("8000.00"), "allow_multiple_active_loans": True},
        )

        loan_1, response_1 = self._approve_and_disburse("5000")
        self.assertEqual(response_1.status_code, 200)  # within cap

        loan_2, response_2 = self._approve_and_disburse("5000")
        self.assertEqual(response_2.status_code, 400)  # would push today's total to 10000 > 8000
        self.assertIn("daily disbursement cap", response_2.json()["detail"])

        loan_2.refresh_from_db()
        self.assertEqual(loan_2.loan_status, LoanApplication.LoanStatus.APPROVED)  # never disbursed

    def test_disbursement_unaffected_when_no_cap_configured(self):
        # No GovernanceSettings row at all — must be a no-op, not an error.
        _, response = self._approve_and_disburse("50000")
        self.assertEqual(response.status_code, 200)
