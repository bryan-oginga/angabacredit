# staff/tests_officer_targets.py
"""
Per-officer targets: an officer's own target overrides the org split, the
others share what the org target leaves, targets carry forward month to
month, and clearing one puts the officer back on the split.
"""
from datetime import date
from decimal import Decimal

from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture

D = Decimal
NOV, DEC, OCT = date(2026, 11, 1), date(2026, 12, 1), date(2026, 10, 1)


class OfficerTargetTests(_ApiMixin, _ReconFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        self.officers = [
            TenantUser.objects.create_loan_officer(
                first_name=f"Officer{i}", last_name="Test", phone_number=f"+25470000017{i}",
                email=f"officer{i}@example.com", password="TestPass123!",
            )
            for i in range(3)
        ]
        from staff.models.collection_target import MonthlyCollectionTarget
        MonthlyCollectionTarget.objects.create(month=NOV, target_amount=D("900000"))
        MonthlyCollectionTarget.objects.create(month=DEC, target_amount=D("900000"))

    def _set(self, officer, month, collection, new_clients=""):
        from staff.api.views.collection_target_views import OfficerTargetView
        return self._call(OfficerTargetView, "post", "/x/", {
            "officer_id": officer.id, "month": month.strftime("%Y-%m"),
            "collection_target": collection, "new_clients_target": new_clients,
        }, fmt="json")

    def test_even_split_without_personal_targets(self):
        from staff.services.collection_performance import get_individual_target
        for o in self.officers:
            self.assertEqual(get_individual_target(NOV, o), D("300000.00"))

    def test_personal_target_overrides_and_others_share_the_rest(self):
        from staff.services.collection_performance import build_performance_summary, get_individual_target
        a, b, c = self.officers
        res = self._set(a, NOV, "500000", "10")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))

        self.assertEqual(get_individual_target(NOV, a), D("500000.00"))
        self.assertEqual(get_individual_target(NOV, b), D("200000.00"))
        self.assertEqual(get_individual_target(NOV, c), D("200000.00"))
        summary = build_performance_summary(a, NOV)
        self.assertEqual(summary["target_source"], "personal")
        self.assertEqual(summary["new_clients_target"], 10)

        # Carries forward into December; October is untouched.
        self.assertEqual(get_individual_target(DEC, a), D("500000.00"))
        self.assertEqual(get_individual_target(OCT, a), D("0.00"))

        # Cleared from December: back on the split, November keeps its target.
        self._set(a, DEC, "")
        self.assertEqual(get_individual_target(DEC, a), D("300000.00"))
        self.assertEqual(get_individual_target(NOV, a), D("500000.00"))

    def test_over_allocated_leaves_the_rest_at_zero(self):
        from staff.services.collection_performance import get_individual_target, get_target_plan
        a, b, _ = self.officers
        self._set(a, NOV, "1000000")
        self.assertEqual(get_individual_target(NOV, b), D("0.00"))
        self.assertTrue(get_target_plan(NOV)["over_allocated"])

    def test_rejects_negative_amounts(self):
        res = self._set(self.officers[0], NOV, "-5")
        self.assertEqual(res.status_code, 400)

    def test_field_agent_can_be_given_a_target_outside_the_split(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from staff.services.collection_performance import build_performance_summary, get_individual_target
        agent = TenantUser.objects.create_loan_officer(
            first_name="Field", last_name="Agent", phone_number="+254700000188",
            email="agent@example.com", password="TestPass123!",
        )
        TenantUser.objects.filter(pk=agent.pk).update(role="agent")
        agent.refresh_from_db()

        self.assertEqual(get_individual_target(NOV, agent), D("0.00"))   # agents don't share the org target
        res = self._set(agent, NOV, "150000")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(get_individual_target(NOV, agent), D("150000.00"))
        self.assertEqual(build_performance_summary(agent, NOV)["target_source"], "personal")
        # Loan officers' split is untouched by an agent's target.
        self.assertEqual(get_individual_target(NOV, self.officers[0]), D("300000.00"))
