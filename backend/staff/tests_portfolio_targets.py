# staff/tests_portfolio_targets.py
"""
The Loan portfolio target method: an officer's target is what falls due on
their own loans, the org target is the officers' total, balances cleared by
a rollover (an offset) aren't counted twice, a rollover keeps the officer,
and a new application is credited to the officer who brought it.
"""
from datetime import date, timedelta
from decimal import Decimal

from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture
from settings.utils import tenant_localdate

D = Decimal


class PortfolioTargetTests(_ApiMixin, _ReconFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Port", last_name="Folio", phone_number="+254700000181",
            email="portfolio@example.com", password="TestPass123!",
        )
        self.month = tenant_localdate().replace(day=1)

    def _method(self, method):
        from staff.api.views.collection_target_views import TargetMethodView
        res = self._call(TargetMethodView, "post", "/x/", {"target_method": method}, fmt="json")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))

    def _assigned_loan(self, principal="10000"):
        loan = self._disbursed_loan(principal)
        loan.assigned_officer = self.officer
        loan.save(update_fields=["assigned_officer"])
        return loan

    def _wide(self):
        today = tenant_localdate()
        return today - timedelta(days=400), today + timedelta(days=400)

    def test_fixed_is_the_default(self):
        from staff.services.collection_performance import get_target_method
        self.assertEqual(get_target_method(), "fixed")

    def test_target_is_what_falls_due_on_the_officers_loans(self):
        from staff.services.collection_performance import (
            get_expected, get_individual_target, get_target_plan, month_bounds,
        )
        loan = self._assigned_loan("10000")
        # Put every instalment in this month so the month's dues are the whole loan.
        loan.repayment_schedule.update(due_date=self.month + timedelta(days=20))
        self._method("portfolio")

        expected = get_expected(self.officer, *month_bounds(self.month))["expected"]
        total = sum((r.amount_due + r.penalty_amount for r in loan.repayment_schedule.all()), D("0"))
        self.assertEqual(expected, total)
        self.assertGreater(total, D("10000"))   # principal plus interest/fees
        self.assertEqual(get_individual_target(self.month, self.officer), total)
        plan = get_target_plan(self.month)
        self.assertEqual(plan["targets"][self.officer.id], (total, "portfolio"))
        self.assertEqual(plan["org_target"], total)

    def test_switching_back_restores_fixed_targets(self):
        from staff.models.collection_target import MonthlyCollectionTarget
        from staff.services.collection_performance import get_org_target_for_month
        MonthlyCollectionTarget.objects.create(month=self.month, target_amount=D("500000"))
        self._method("portfolio")
        self.assertEqual(get_org_target_for_month(self.month), D("0.00"))   # no loans yet
        self._method("fixed")
        self.assertEqual(get_org_target_for_month(self.month), D("500000.00"))

    def test_org_target_cannot_be_typed_under_portfolio(self):
        from staff.api.views.collection_target_views import CollectionTargetView
        self._method("portfolio")
        res = self._call(CollectionTargetView, "post", "/x/", {"target_amount": "1000"}, fmt="json")
        self.assertEqual(res.status_code, 400)

    def test_saving_new_clients_only_keeps_the_stored_collection_target(self):
        from staff.api.views.collection_target_views import OfficerTargetView
        from staff.models.officer_target import OfficerTarget
        m = self.month.strftime("%Y-%m")
        self._call(OfficerTargetView, "post", "/x/", {"officer_id": self.officer.id, "month": m,
                                                      "collection_target": "70000"}, fmt="json")
        res = self._call(OfficerTargetView, "post", "/x/", {"officer_id": self.officer.id, "month": m,
                                                            "new_clients_target": "5"}, fmt="json")
        self.assertEqual(res.status_code, 200, res.data)
        row = OfficerTarget.objects.get(officer=self.officer, month=self.month)
        self.assertEqual(row.collection_target, D("70000.00"))
        self.assertEqual(row.new_clients_target, 5)

    def test_rollover_keeps_the_officer_and_the_offset_is_not_counted_twice(self):
        from loans.services.rollover_service import LoanRolloverService
        from staff.services.collection_performance import get_expected
        loan = self._assigned_loan("10000")
        self._repay(loan, D("2000"))
        before = get_expected(self.officer, *self._wide())

        new_loan = LoanRolloverService.rollover(loan, performed_by="test", check_eligibility=False)
        self.assertEqual(new_loan.assigned_officer_id, self.officer.id)

        after = get_expected(self.officer, *self._wide())
        new_dues = sum((r.amount_due + r.penalty_amount for r in new_loan.repayment_schedule.all()), D("0"))
        # Old loan now counts only the 2,000 actually paid; the rest is due on the new loan.
        self.assertEqual(after["expected"], D("2000") + new_dues)
        self.assertLess(after["expected"], before["expected"] + new_dues)
        self.assertEqual(after["expected_paid"], before["expected_paid"])   # a rollover is not a collection

    def test_new_application_is_credited_to_the_officer(self):
        from types import SimpleNamespace
        from loans.api.serializers.add_loan_serializer import _officer_for_new_loan
        by_officer = SimpleNamespace(tenant_user=self.officer)
        by_admin = SimpleNamespace(tenant_user=self.admin)
        self.assertEqual(_officer_for_new_loan(by_officer, self.member), self.officer)
        self.assertIsNone(_officer_for_new_loan(by_admin, self.member))
        self.member.account_manager = self.officer
        self.member.save(update_fields=["account_manager"])
        self.assertEqual(_officer_for_new_loan(by_admin, self.member), self.officer)

    def _apply(self, by, officer_id):
        from types import SimpleNamespace
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        type(self.other).objects.filter(pk=self.other.pk).update(is_activated=True)
        ser = AddLoanApplicationSerializer(
            data={"applicant": self.other.id, "loan_product": self.product.id, "principal_amount": "5000",
                  "assigned_officer": officer_id},
            context={"request": SimpleNamespace(tenant_user=by, user=None)},
        )
        self.assertTrue(ser.is_valid(), ser.errors)
        return ser.save()

    def test_admin_picks_the_officer_on_the_application(self):
        loan = self._apply(self.admin, self.officer.id)
        self.assertEqual(loan.assigned_officer_id, self.officer.id)

    def test_a_loan_officer_cannot_credit_someone_else(self):
        from tenant_accounts.models.tenant_user import TenantUser
        other = TenantUser.objects.create_loan_officer(
            first_name="Other", last_name="Officer", phone_number="+254700000182",
            email="other.officer@example.com", password="TestPass123!",
        )
        loan = self._apply(self.officer, other.id)
        self.assertEqual(loan.assigned_officer_id, self.officer.id)

    def test_any_staff_member_can_be_assigned_and_owns_the_loan_once(self):
        from loans.api.views.loan_officer_assignment import AssignLoanOfficerAPIView
        from staff.services.collection_performance import get_expected, get_target_plan
        from tenant_accounts.models.tenant_user import TenantUser
        agent = TenantUser.objects.create_agent(
            first_name="Field", last_name="Agent", phone_number="+254700000183",
            email="field.agent@example.com", password="TestPass123!",
        )
        loan = self._disbursed_loan("10000")
        loan.repayment_schedule.update(due_date=self.month + timedelta(days=20))
        res = self._call(AssignLoanOfficerAPIView, "patch", f"/x/{loan.pk}/", {"officer_id": agent.id},
                         fmt="json", pk=loan.pk)
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))

        # The client's account manager no longer counts a loan assigned to someone else.
        self.member.account_manager = self.officer
        self.member.save(update_fields=["account_manager"])
        span = (self.month, self.month + timedelta(days=40))
        self.assertGreater(get_expected(agent, *span)["expected"], 0)

        self._method("portfolio")
        plan = get_target_plan(self.month)
        self.assertEqual(plan["targets"][agent.id][1], "portfolio")
        self.assertEqual(plan["org_target"], sum(t[0] for t in plan["targets"].values()))
        self.assertEqual(plan["targets"][self.officer.id][0], D("0.00"))
