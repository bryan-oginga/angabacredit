# group_lending/tests.py
"""
Group lending: the savings multiplier caps a member's loan, a group in
arrears blocks new loans, the rest of the group become guarantors, savings
are refunded only with no open loan, savings can pay a loan, a meeting
records repayments and savings together (all or nothing), and savings move
through the books when accounting is on.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import RequestFactory
from rest_framework import serializers

from group_lending import services
from group_lending.models import GroupLendingSettings, GroupLoan, LendingGroup
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService


class _GroupSetup(_MigratedTenantTestCase):
    """A five-member group, an admin and a weekly product."""

    def setUp(self):
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from settings.models.tenant_features import TenantFeatures
        from tenant_accounts.models.tenant_user import TenantUser

        tf, _ = TenantFeatures.objects.get_or_create(pk=1)
        tf.features = {**(tf.features or {}), "group_lending": True}
        tf.save()
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        GroupLendingSettings.objects.update_or_create(pk=1, defaults={
            "enabled": True, "savings_multiplier": Decimal("3"), "min_group_size": 5,
            "block_when_group_in_arrears": True, "group_guarantees": True,
        })
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Group", last_name="Admin", phone_number="+254700000300",
            email="group.admin@example.com", password="TestPass123!",
        )
        self.group = LendingGroup.objects.create(name="Umoja Women")
        self.members = []
        for i in range(5):
            m = Member.objects.create(
                tenant_user=TenantUser.objects.create_member(
                    first_name=f"Mama{i}", last_name="Umoja", phone_number=f"+25470000031{i}"),
                is_activated=True, credit_score=90, loan_limit=Decimal("1000000"),
            )
            services.add_member(self.group, m)
            self.members.append(m)
        self.product = LoanProduct.objects.create(
            name="Group", interest_rate=Decimal("10.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("1000000"), min_amount=Decimal("100"),
            minimum_credit_score=0,
        )

    def _apply(self, member, amount):
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        request = RequestFactory().post("/")
        request.user = self.admin.user
        s = AddLoanApplicationSerializer(data={
            "applicant": member.pk, "loan_product": self.product.pk, "principal_amount": str(amount),
        }, context={"request": request})
        s.is_valid(raise_exception=True)
        return s.save()

    def _disbursed(self, member, amount, when=None):
        loan = LoanApplication.objects.create(applicant=member, loan_product=self.product,
                                              principal_amount=Decimal(amount))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=(when or date.today()).isoformat())
        loan.refresh_from_db()
        return loan


class GroupLendingTests(_GroupSetup):

    def test_savings_multiplier_caps_the_loan(self):
        borrower = self.members[0]
        services.deposit(borrower, "1000")
        with self.assertRaises(serializers.ValidationError) as ctx:
            self._apply(borrower, 3500)
        self.assertIn("allows up to KES 3,000", str(ctx.exception))
        loan = self._apply(borrower, 3000)
        self.assertEqual(GroupLoan.objects.get(loan=loan).group, self.group)

    def test_group_members_become_guarantors(self):
        borrower = self.members[0]
        services.deposit(borrower, "1000")
        loan = self._apply(borrower, 2000)
        guarantors = set(loan.guarantors.values_list("member_id", flat=True))
        self.assertEqual(guarantors, {m.pk for m in self.members[1:]})

    def test_small_group_cannot_borrow(self):
        membership = self.group.memberships.get(member=self.members[4])
        services.remove_member(membership)
        services.deposit(self.members[0], "1000")
        with self.assertRaises(serializers.ValidationError) as ctx:
            self._apply(self.members[0], 1000)
        self.assertIn("at least 5", str(ctx.exception))

    def test_group_in_arrears_blocks_new_loans(self):
        self._disbursed(self.members[1], "4000", when=date.today() - timedelta(days=60))
        services.deposit(self.members[0], "1000")
        with self.assertRaises(serializers.ValidationError) as ctx:
            self._apply(self.members[0], 1000)
        self.assertIn("in arrears", str(ctx.exception))

    def test_no_rules_when_feature_off(self):
        from settings.models.tenant_features import TenantFeatures
        tf = TenantFeatures.objects.get(pk=1)
        tf.features = {**tf.features, "group_lending": False}
        tf.save()
        loan = self._apply(self.members[0], 5000)   # no savings, still allowed
        self.assertFalse(GroupLoan.objects.filter(loan=loan).exists())

    def test_refund_only_without_open_loan(self):
        borrower = self.members[0]
        services.deposit(borrower, "2000")
        self._disbursed(borrower, "1000")
        with self.assertRaises(services.GroupLendingError):
            services.refund(borrower, "500")
        self.assertEqual(services.savings_balance(borrower), Decimal("2000"))

    def test_apply_savings_to_loan(self):
        borrower = self.members[0]
        services.deposit(borrower, "2000")
        loan = self._disbursed(borrower, "1000")
        before = loan.outstanding_balance
        services.apply_to_loan(borrower, loan, "500", recorded_by="Admin")
        loan.refresh_from_db()
        self.assertEqual(loan.outstanding_balance, before - Decimal("500"))
        self.assertEqual(services.savings_balance(borrower), Decimal("1500"))

    def test_meeting_records_repayments_and_savings(self):
        borrower = self.members[0]
        loan = self._disbursed(borrower, "1000")
        before = loan.outstanding_balance
        result = services.record_collection(self.group, [
            {"member_id": borrower.pk, "repayment": "300", "savings": "200"},
            {"member_id": self.members[1].pk, "repayment": "0", "savings": "150"},
        ], date=date.today(), method="cash", recorded_by="Officer")
        self.assertEqual(result["count"], 2)
        loan.refresh_from_db()
        self.assertEqual(loan.outstanding_balance, before - Decimal("300"))
        self.assertEqual(services.savings_balance(self.members[1]), Decimal("150"))

    def test_meeting_is_all_or_nothing(self):
        with self.assertRaises(services.GroupLendingError):
            services.record_collection(self.group, [
                {"member_id": self.members[1].pk, "savings": "150"},
                {"member_id": self.members[2].pk, "repayment": "100"},   # no running loan
            ], date=date.today())
        self.assertEqual(services.savings_balance(self.members[1]), Decimal("0"))

    def test_one_group_per_member(self):
        other = LendingGroup.objects.create(name="Other")
        with self.assertRaises(services.GroupLendingError):
            services.add_member(other, self.members[0])

    def test_savings_post_to_the_books(self):
        from finance.models.accounting import JournalLine, LedgerSettings
        from finance.services import accounting_service as acc
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.update_or_create(pk=1, defaults={"enabled": True})
        borrower = self.members[0]
        services.deposit(borrower, "2000", method="mpesa")
        loan = self._disbursed(borrower, "1000")
        services.apply_to_loan(borrower, loan, "500")

        def balance(code):
            lines = JournalLine.objects.filter(account__code=code, entry__is_reversed=False)
            return sum((l.credit - l.debit for l in lines), Decimal("0"))
        self.assertEqual(balance(acc.GROUP_SAVINGS), Decimal("1500.00"))


class GroupLendingApiTests(_GroupSetup):
    """The endpoints: plan gate, permissions, and a meeting through the API."""

    def _call(self, view_cls, method, user, data=None, **kwargs):
        from rest_framework.test import APIRequestFactory, force_authenticate
        request = getattr(APIRequestFactory(), method)("/api/v1/groups/", data or {}, format="json")
        force_authenticate(request, user=user.user)
        return view_cls.as_view(**kwargs.pop("init", {}))(request, **kwargs)

    def test_feature_off_blocks_the_api(self):
        from group_lending.views import GroupListCreateView
        from settings.models.tenant_features import TenantFeatures
        tf = TenantFeatures.objects.get(pk=1)
        tf.features = {**tf.features, "group_lending": False}
        tf.save()
        self.assertEqual(self._call(GroupListCreateView, "get", self.admin).status_code, 403)

    def test_list_create_and_meeting(self):
        from group_lending.views import GroupCollectionView, GroupListCreateView
        r = self._call(GroupListCreateView, "get", self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data[0]["members"], 5)
        r = self._call(GroupListCreateView, "post", self.admin, {"name": "Tumaini"})
        self.assertEqual(r.status_code, 201)
        r = self._call(GroupCollectionView, "post", self.admin, {
            "date": date.today().isoformat(), "method": "mpesa",
            "rows": [{"member_id": self.members[0].pk, "savings": "250"}],
        }, pk=self.group.pk)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(services.savings_balance(self.members[0]), Decimal("250"))

    def test_officer_without_withdraw_cannot_refund(self):
        from group_lending.views import SavingsMovementView
        from tenant_accounts.models.tenant_user import TenantUser
        officer = TenantUser.objects.create_loan_officer(
            first_name="Field", last_name="Officer", phone_number="+254700000399",
            email="field.officer@example.com", password="TestPass123!",
        )
        services.deposit(self.members[0], "500")
        r = self._call(SavingsMovementView, "post", officer, {"amount": "100"},
                       init={"action": "refund"}, member_id=self.members[0].pk)
        self.assertEqual(r.status_code, 403)

    def test_org_switch_off_hides_groups(self):
        from group_lending.views import GroupListCreateView, GroupSettingsView
        GroupLendingSettings.objects.filter(pk=1).update(enabled=False)
        self.assertEqual(self._call(GroupListCreateView, "get", self.admin).status_code, 403)
        self.assertFalse(services.feature_on())
        # The switch itself stays reachable so an admin can turn it back on.
        r = self._call(GroupSettingsView, "patch", self.admin, {"enabled": True})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(services.feature_on())
