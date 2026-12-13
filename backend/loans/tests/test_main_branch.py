# loans/tests/test_main_branch.py
"""
Main Branch: every multi-branch organisation has one, it can't be removed,
it owns records with no branch, and new records follow the branch the admin
is viewing (navbar switcher → ?branch_id=).
"""
import json
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from branch.models import Branch
from branch.utils import MAIN_BRANCH_CODE
from insights.tests import _MigratedTenantTestCase
from lendpoint.common.scoping import branch_q
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct


class MainBranchTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Branch", last_name="Admin", phone_number="+254700000070",
            email="branch.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Unbranched", last_name="Client", phone_number="+254700000071",
            ),
            credit_score=90, loan_limit=Decimal("1000000.00"),
        )

    def _call(self, method, path, payload=None, query=""):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        headers = dict(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
                       HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        url = f"/api/v1/branches/{path}{query}"
        if method in ("get", "delete"):
            return getattr(Client(), method)(url, **headers)
        return getattr(Client(), method)(url, data=json.dumps(payload or {}), content_type="application/json", **headers)

    def test_main_branch_created_listed_first_and_protected(self):
        Branch.objects.create(name="Changamwe", code="MBSA")
        listed = self._call("get", "").json()
        self.assertEqual(listed[0]["code"], MAIN_BRANCH_CODE)
        self.assertTrue(listed[0]["is_main"])
        self.assertFalse(listed[1]["is_main"])
        self.assertEqual(len(self._call("get", "").json()), 2)          # created once only

        main_id = listed[0]["id"]
        self.assertEqual(self._call("delete", f"{main_id}/").status_code, 400)
        self.assertEqual(self._call("patch", f"{main_id}/", {"is_active": False}).status_code, 400)
        self.assertEqual(self._call("patch", f"{main_id}/", {"code": "HQ"}).status_code, 400)
        renamed = self._call("patch", f"{main_id}/", {"name": "Head Office"})
        self.assertEqual(renamed.status_code, 200, renamed.content)
        self.assertEqual(self._call("post", "", {"name": "X", "code": MAIN_BRANCH_CODE}).status_code, 400)

    def test_main_branch_owns_records_without_a_branch(self):
        from branch.utils import get_or_create_main_branch
        main = get_or_create_main_branch()
        other = Branch.objects.create(name="Changamwe", code="MBSA")
        product = LoanProduct.objects.create(
            name="P", interest_rate=Decimal("20"), loan_duration=28, installment_frequency=7,
            max_amount=Decimal("100000"), min_amount=Decimal("100"), minimum_credit_score=0,
        )
        unbranched = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                                    principal_amount=Decimal("1000"))
        self.assertIsNone(unbranched.branch_id)

        in_main = LoanApplication.objects.filter(branch_q("branch", main.id))
        in_other = LoanApplication.objects.filter(branch_q("branch", other.id))
        self.assertIn(unbranched, in_main)
        self.assertNotIn(unbranched, in_other)

    def test_new_client_goes_to_the_branch_being_viewed(self):
        other = Branch.objects.create(name="Changamwe", code="MBSA")
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name

        def add_member(phone, query=""):
            return Client().post(                       # multipart, as the Add Client form sends
                f"/api/v1/members/add/{query}",
                data={"first_name": "New", "last_name": "Client", "phone_number": phone},
                HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
                HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
            )

        from tenant_accounts.models.tenant_user import TenantUser
        res = add_member("0712000001", f"?branch_id={other.id}")
        self.assertIn(res.status_code, (200, 201), res.content)
        self.assertEqual(TenantUser.objects.get(phone_number__endswith="712000001").branch_id, other.id)

        res = add_member("0712000002")
        self.assertIn(res.status_code, (200, 201), res.content)
        self.assertEqual(TenantUser.objects.get(phone_number__endswith="712000002").branch.code, MAIN_BRANCH_CODE)


class BranchPerformanceReportTests(MainBranchTests):
    # Reuse the fixture only — the inherited Main Branch tests run in their own class.
    test_main_branch_created_listed_first_and_protected = None
    test_main_branch_owns_records_without_a_branch = None
    test_new_client_goes_to_the_branch_being_viewed = None

    def _report(self, user, query=""):
        refresh = RefreshToken.for_user(user.user)
        refresh["schema"] = connection.schema_name
        return Client().get(
            f"/api/v1/loans/reports/pack/branches/{query}",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_branches_side_by_side(self):
        from branch.utils import get_or_create_main_branch
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        main = get_or_create_main_branch()
        mombasa = Branch.objects.create(name="Changamwe", code="MBSA")
        product = LoanProduct.objects.create(
            name="P", interest_rate=Decimal("20"), loan_duration=28, installment_frequency=7,
            max_amount=Decimal("100000"), min_amount=Decimal("100"), minimum_credit_score=0,
            legal_fee_rate=Decimal("0"), processing_fee=Decimal("0"),
        )
        coast = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Coast", last_name="Client",
                                                         phone_number="+254700000072", branch=mombasa),
            credit_score=90, loan_limit=Decimal("1000000"),
        )
        for member, amount in ((self.member, "10000"), (coast, "4000")):      # self.member has no branch → Main
            loan = LoanApplication.objects.create(applicant=member, loan_product=product, principal_amount=Decimal(amount))
            LoanApprovalService.approve(loan, approved_by=self.admin)
            LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)

        res = self._report(self.admin, f"?branch_id={mombasa.id}")     # switcher setting must not narrow it
        self.assertEqual(res.status_code, 200, res.content)
        rows = {r["branch"]: r for r in res.json()["rows"]}
        self.assertEqual(list(rows)[0], f"{main.name} (Main)")
        self.assertEqual(Decimal(str(rows[f"{main.name} (Main)"]["principal"])), Decimal("10000"))
        self.assertEqual(Decimal(str(rows["Changamwe"]["principal"])), Decimal("4000"))
        self.assertEqual(rows["Changamwe"]["clients"], 1)
        self.assertEqual(Decimal(str(res.json()["totals"]["principal"])), Decimal("14000"))

        manager = TenantUser.objects.create_branch_manager(
            first_name="Coast", last_name="Manager", phone_number="+254700000073",
            email="coast.manager@example.com", password="TestPass123!", branch=mombasa,
        )
        own = self._report(manager).json()["rows"]
        self.assertEqual([r["branch"] for r in own], ["Changamwe"])


class SwitcherCoverageTests(MainBranchTests):
    """Dashboard (analytics), staff list and officer list follow the navbar branch switcher."""
    test_main_branch_created_listed_first_and_protected = None
    test_main_branch_owns_records_without_a_branch = None
    test_new_client_goes_to_the_branch_being_viewed = None

    def _get(self, path, user=None):
        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        return Client().get(
            path, HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_dashboard_staff_and_officers_follow_switch(self):
        from branch.utils import get_or_create_main_branch
        from members.models.member import Member
        from staff.models.staff import Staff
        from tenant_accounts.models.tenant_user import TenantUser

        main = get_or_create_main_branch()
        coast = Branch.objects.create(name="Changamwe", code="MBSA")
        Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="C", last_name="M", phone_number="+254700000074",
                                                         branch=coast),
            credit_score=90, loan_limit=Decimal("1000"),
        )
        officer = TenantUser.objects.create_loan_officer(
            first_name="Coast", last_name="Officer", phone_number="+254700000075",
            email="coast.officer@example.com", password="TestPass123!", branch=coast,
        )
        Staff.objects.get_or_create(tenant_user=officer, defaults={"job_title": "Loan Officer"})
        Staff.objects.get_or_create(tenant_user=self.admin, defaults={"job_title": "Admin"})  # no branch → Main

        self.assertEqual(self._get("/api/v1/analytics/overview/").json()["members_count"], 2)
        self.assertEqual(self._get(f"/api/v1/analytics/overview/?branch_id={coast.id}").json()["members_count"], 1)
        self.assertEqual(self._get(f"/api/v1/analytics/overview/?branch_id={main.id}").json()["members_count"], 1)

        def staff_names(query=""):
            data = self._get(f"/api/v1/staff/staff-list/{query}").json()
            return len(data.get("results", data))
        self.assertEqual(staff_names(), 2)
        self.assertEqual(staff_names(f"?branch_id={coast.id}"), 1)

        officers = self._get(f"/api/v1/staff/loan-officers/?branch_id={main.id}").json()
        self.assertEqual(len(officers.get("results", officers)), 0)
        officers = self._get(f"/api/v1/staff/loan-officers/?branch_id={coast.id}").json()
        self.assertEqual(len(officers.get("results", officers)), 1)

    def test_members_cannot_read_org_dashboard(self):
        self.member.tenant_user.is_active = True
        self.member.tenant_user.save(update_fields=["is_active"])
        res = self._get("/api/v1/analytics/overview/", user=self.member.tenant_user)
        self.assertIn(res.status_code, (401, 403))
