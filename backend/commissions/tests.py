"""
Commissions: earned once per new client (by the referring client and by the
staff member who brought them in), on activation or on the first loan; the
monthly staff target bonus; paying and voiding; cancelling.
"""
from decimal import Decimal
from unittest import mock

from rest_framework.test import APIRequestFactory, force_authenticate

from commissions.models import Commission, CommissionPayout, EarnerType
from commissions.services.commission_service import CommissionService
from loans.tests.test_accounting import _LoanFixture

D = Decimal
NOTIFY = "commissions.services.commission_service.CommissionService._notify"


class _Fixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Olive", last_name="Officer", phone_number="+254700000095",
            email="olive@example.com", password="TestPass123!",
        )
        self.referrer = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Rita", last_name="Referrer",
                                                         phone_number="+254700000096"),
            is_activated=True,
        )
        # self.member (from the loan fixture) is the new client.
        self.member.referred_by = self.referrer
        self.member.referred_by_staff = self.officer
        self.member.save(update_fields=["referred_by", "referred_by_staff"])

        self.gov, _ = GovernanceSettings.objects.get_or_create(id=1)
        self.gov.client_commissions_enabled = True
        self.gov.client_commission_amount = D("150")
        self.gov.staff_commissions_enabled = True
        self.gov.staff_commission_amount = D("200")
        self.gov.commission_trigger = "first_loan"
        self.gov.save()

        patcher = mock.patch(NOTIFY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _new_client(self, phone, **fields):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        return Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="New", last_name=phone[-3:], phone_number=phone),
            credit_score=90, loan_limit=D("1000000.00"), **fields,
        )


class EarningTests(_Fixture):

    def test_first_loan_earns_both_sides_once(self):
        loan = self._disbursed_loan("10000")
        rows = Commission.objects.filter(referred_member=self.member)
        self.assertEqual(rows.count(), 2)
        client = rows.get(earner_type=EarnerType.CLIENT)
        staff = rows.get(earner_type=EarnerType.STAFF)
        self.assertEqual((client.member, client.amount), (self.referrer, D("150")))
        self.assertEqual((staff.staff, staff.amount), (self.officer, D("200")))
        self.assertEqual(staff.loan, loan)

        # A second loan earns nothing more.
        self.gov.allow_multiple_active_loans = True
        self.gov.client_commission_amount = D("999")
        self.gov.save()
        CommissionService.on_loan_disbursed(self._second_loan())
        self.assertEqual(Commission.objects.filter(referred_member=self.member).count(), 2)
        client.refresh_from_db()
        self.assertEqual(client.amount, D("150"))   # snapshot, not rewritten

    def _second_loan(self):
        from loans.models.loan_application import LoanApplication
        from django.utils import timezone
        return LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=D("5000"),
            disbursement_date=timezone.now(),
        )

    def test_percent_of_first_loan(self):
        self.gov.client_commission_type = "percent"
        self.gov.client_commission_amount = D("1.5")   # 1.5% of 10,000 = 150
        self.gov.save()
        self._disbursed_loan("10000")
        rows = Commission.objects.filter(referred_member=self.member)
        self.assertEqual(rows.get(earner_type=EarnerType.CLIENT).amount, D("150.00"))
        self.assertEqual(rows.get(earner_type=EarnerType.STAFF).amount, D("200"))   # still flat

    def test_percent_rejected_with_activation_trigger(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        ser = GovernanceSettingsSerializer(self.gov, data={
            "staff_commission_type": "percent", "commission_trigger": "activation",
        }, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("staff_commission_type", ser.errors)
        ser = GovernanceSettingsSerializer(self.gov, data={
            "staff_commission_type": "percent", "staff_commission_amount": "150",
        }, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("staff_commission_amount", ser.errors)

    def test_switched_off_side_earns_nothing(self):
        self.gov.client_commissions_enabled = False
        self.gov.save()
        self._disbursed_loan("10000")
        self.assertEqual(
            list(Commission.objects.values_list("earner_type", flat=True)), [EarnerType.STAFF],
        )

    def test_activation_trigger(self):
        from members.services.member_activation_service import MemberActivationService
        self.gov.commission_trigger = "activation"
        self.gov.save()
        client = self._new_client("+254700000097", is_kyc_verified=True,
                                  referred_by=self.referrer, referred_by_staff=self.officer)
        MemberActivationService.activate(client)
        self.assertEqual(Commission.objects.filter(referred_member=client).count(), 2)
        # ...and then the first loan earns nothing extra.
        self._disbursed_loan("10000")
        self.assertEqual(Commission.objects.filter(referred_member=self.member).count(), 0)

    def test_imported_loans_never_earn(self):
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.models.loan_application import LoanApplication
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("5000"))
        GeneralLedgerService.record_disbursement(member=self.member, loan=loan, amount=D("5000"),
                                                 ledger_origin="bulk_import")
        self.assertFalse(Commission.objects.exists())

    def test_monthly_target_bonus_once(self):
        self.gov.staff_monthly_client_target = 2
        self.gov.staff_target_bonus = D("1000")
        self.gov.save()
        self._disbursed_loan("10000")
        self.assertFalse(Commission.objects.filter(kind="target_bonus").exists())

        for phone in ("+254700000081", "+254700000082"):
            self.member = self._new_client(phone, referred_by_staff=self.officer)
            self._disbursed_loan("10000")
        bonus = Commission.objects.get(kind="target_bonus")
        self.assertEqual((bonus.staff, bonus.amount), (self.officer, D("1000")))

    def test_referral_target_pays_once_per_full_target(self):
        """Target 3 at 1,000: clients count as 0s; the 3rd and 6th each earn 1,000. Client side only here."""
        self.gov.client_commission_amount = D("1000")
        self.gov.client_commission_target = 3
        self.gov.save()
        phones = ["+254700000071", "+254700000072", "+254700000073", "+254700000074", "+254700000075"]
        self._disbursed_loan("10000")                     # self.member: 1 of 3
        mine = Commission.objects.filter(earner_type=EarnerType.CLIENT, member=self.referrer)
        self.assertEqual(list(mine.values_list("kind", "amount")), [("referral", D("0"))])
        for i, phone in enumerate(phones):
            self.member = self._new_client(phone, referred_by=self.referrer)
            self._disbursed_loan("10000")
            reached = mine.filter(kind="referral_target").count()
            self.assertEqual(reached, (i + 2) // 3, f"after client {i + 2}")
        self.assertEqual(CommissionService.totals(mine)["pending"], D("2000"))
        self.assertEqual(CommissionService.totals(mine)["clients"], 6)
        # The staff side has no target: 200 per client, as before.
        staff = Commission.objects.filter(earner_type=EarnerType.STAFF, kind="referral")
        self.assertEqual(staff.first().amount, D("200"))

    def test_referral_target_rejected_with_percent(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        s = GovernanceSettingsSerializer(self.gov, data={"client_commission_type": "percent",
                                                         "client_commission_target": 3}, partial=True)
        self.assertFalse(s.is_valid())
        self.assertIn("client_commission_target", s.errors)

    def test_commission_failure_never_blocks_disbursement(self):
        with mock.patch.object(CommissionService, "accrue_for", side_effect=RuntimeError("boom")):
            loan = self._disbursed_loan("10000")
        from loans.models.loan_application import LoanApplication
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertFalse(Commission.objects.exists())


class PayingTests(_Fixture):

    def setUp(self):
        super().setUp()
        self.gov.staff_commission_amount = D("200")
        self.gov.save()
        self._disbursed_loan("10000")
        self.member = self._new_client("+254700000083", referred_by_staff=self.officer)
        self._disbursed_loan("10000")   # officer is now owed 400

    def test_partial_payment_oldest_first_then_void(self):
        payout = CommissionService.pay_out(
            earner_type=EarnerType.STAFF, earner_id=self.officer.pk, paid_by=self.admin.user,
            method="payroll", amount="300",
        )
        statuses = list(Commission.objects.filter(staff=self.officer).order_by("created_at", "id")
                        .values_list("status", "paid_amount"))
        self.assertEqual(statuses, [("paid", D("200")), ("partial", D("100"))])

        with self.assertRaises(ValueError):   # only 100 left
            CommissionService.pay_out(earner_type=EarnerType.STAFF, earner_id=self.officer.pk,
                                      paid_by=self.admin.user, method="cash", amount="150")

        CommissionService.void_payout(payout_id=payout.pk)
        self.assertFalse(CommissionPayout.objects.exists())
        self.assertEqual(
            set(Commission.objects.filter(staff=self.officer).values_list("status", flat=True)), {"pending"},
        )

    def test_cancel(self):
        c = Commission.objects.filter(staff=self.officer).first()
        CommissionService.cancel(commission_id=c.pk, user=self.admin.user)
        totals = CommissionService.totals(Commission.objects.filter(staff=self.officer))
        self.assertEqual(totals["earned"], D("200"))


class ApiTests(_Fixture):
    factory = APIRequestFactory()

    def _get(self, view, user, path="/x/", **params):
        request = self.factory.get(path, params)
        force_authenticate(request, user=user)
        return view.as_view()(request)

    def test_overview_mine_and_portal(self):
        from commissions.api.portal_views import MemberCommissionsView
        from commissions.api.views import CommissionOverviewView, MyCommissionsView
        self._disbursed_loan("10000")

        res = self._get(CommissionOverviewView, self.admin.user, earner_type="staff")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["earners"][0]["all_time"]["pending"], D("200"))

        # A loan officer can't see everyone's, but sees their own.
        self.assertEqual(self._get(CommissionOverviewView, self.officer.user).status_code, 403)
        mine = self._get(MyCommissionsView, self.officer.user)
        self.assertEqual(mine.status_code, 200, mine.data)
        self.assertEqual(mine.data["totals"]["earned"], D("200"))

        portal = self._get(MemberCommissionsView, self.referrer.tenant_user.user)
        self.assertEqual(portal.status_code, 200, portal.data)
        self.assertEqual(portal.data["totals"]["earned"], D("150"))
        self.assertEqual(portal.data["referred"][0]["commission"], "earned")

    def test_add_member_credits_registering_officer(self):
        from members.api.serializers.add_member_serializer import AddMemberSerializer
        request = self.factory.post("/x/")
        request.tenant_user = self.officer
        ser = AddMemberSerializer(data={
            "first_name": "Walk", "last_name": "In", "phone_number": "+254700000084",
            "referred_by": self.referrer.pk,
        }, context={"request": request})
        self.assertTrue(ser.is_valid(), ser.errors)
        m = ser.save()
        self.assertEqual((m.referred_by, m.referred_by_staff), (self.referrer, self.officer))

    def test_signup_link_code_resolves(self):
        from commissions.services.referrals import resolve_referrer
        self.assertEqual(resolve_referrer(self.referrer.membership_number), (self.referrer, None))
        self.assertEqual(resolve_referrer(self.officer.staff_id), (None, self.officer))
        self.assertEqual(resolve_referrer("Rita 0700 000 096"), (self.referrer, None))
        self.assertEqual(resolve_referrer("nobody"), (None, None))


class LoanClearedTests(_Fixture):
    """The loan's staff owner earns once per loan when it is fully repaid."""

    def setUp(self):
        super().setUp()
        # Only the loan-cleared commission, so the new-client ones don't get in the way.
        self.gov.client_commissions_enabled = False
        self.gov.staff_commissions_enabled = False
        self.gov.loan_cleared_commission_enabled = True
        self.gov.loan_cleared_commission_amount = D("250")
        self.gov.save()

    def _cleared(self):
        return Commission.objects.filter(kind=Commission.Kind.LOAN_CLEARED)

    def _assigned_loan(self, principal="10000"):
        loan = self._disbursed_loan(principal)
        loan.assigned_officer = self.officer
        loan.save(update_fields=["assigned_officer"])
        return loan

    def test_assignee_earns_when_loan_cleared_once(self):
        loan = self._assigned_loan()
        self._repay(loan, "1000")
        self.assertFalse(self._cleared().exists())   # part-paid earns nothing

        self._repay(loan, loan.outstanding_balance)
        self.assertEqual(loan.loan_status, loan.LoanStatus.CLOSED)
        c = self._cleared().get()
        self.assertEqual((c.staff, c.loan, c.referred_member, c.amount), (self.officer, loan, self.member, D("250")))
        self.assertEqual(c.earner_type, EarnerType.STAFF)

        # Closing it again (a recalculation) earns nothing more.
        loan.update_completion_status()
        CommissionService.on_loan_cleared(loan)
        self.assertEqual(self._cleared().count(), 1)

    def test_unassigned_loan_goes_to_account_manager(self):
        self.member.account_manager = self.officer
        self.member.save(update_fields=["account_manager"])
        loan = self._disbursed_loan()
        self.assertIsNone(loan.assigned_officer_id)
        self._repay(loan, loan.outstanding_balance)
        self.assertEqual(self._cleared().get().staff, self.officer)

    def test_percent_of_principal(self):
        self.gov.loan_cleared_commission_type = "percent"
        self.gov.loan_cleared_commission_amount = D("2")   # 2% of 10,000 = 200
        self.gov.save()
        loan = self._assigned_loan("10000")
        self._repay(loan, loan.outstanding_balance)
        self.assertEqual(self._cleared().get().amount, D("200.00"))

    def test_switched_off_earns_nothing(self):
        self.gov.loan_cleared_commission_enabled = False
        self.gov.save()
        loan = self._assigned_loan()
        self._repay(loan, loan.outstanding_balance)
        self.assertFalse(self._cleared().exists())

    def test_new_client_and_loan_cleared_both_earn(self):
        self.gov.staff_commissions_enabled = True
        self.gov.staff_commission_amount = D("250")
        self.gov.save()
        loan = self._assigned_loan()
        self._repay(loan, loan.outstanding_balance)
        kinds = sorted(Commission.objects.filter(staff=self.officer).values_list("kind", flat=True))
        self.assertEqual(kinds, [Commission.Kind.LOAN_CLEARED, Commission.Kind.REFERRAL])
        self.assertEqual(CommissionService.totals(Commission.objects.filter(staff=self.officer))["earned"], D("500"))

    def test_failure_never_blocks_closing_the_loan(self):
        loan = self._assigned_loan()
        with mock.patch.object(CommissionService, "accrue_loan_cleared", side_effect=RuntimeError("boom")):
            self._repay(loan, loan.outstanding_balance)
        self.assertEqual(loan.loan_status, loan.LoanStatus.CLOSED)
        self.assertFalse(self._cleared().exists())

    def test_percent_over_100_rejected(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        ser = GovernanceSettingsSerializer(self.gov, data={
            "loan_cleared_commission_type": "percent", "loan_cleared_commission_amount": "150",
        }, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("loan_cleared_commission_amount", ser.errors)


class InterestCommissionTests(_Fixture):
    """The loan's staff owner earns a % of the interest in each repayment, as it comes in."""

    def setUp(self):
        super().setUp()
        self.gov.client_commissions_enabled = False
        self.gov.staff_commissions_enabled = False
        self.gov.interest_commission_enabled = True
        self.gov.interest_commission_percent = D("10")
        self.gov.save()

    def _interest(self):
        return Commission.objects.filter(kind=Commission.Kind.INTEREST)

    def _assigned_loan(self, principal="10000"):
        loan = self._disbursed_loan(principal)
        loan.assigned_officer = self.officer
        loan.save(update_fields=["assigned_officer"])
        return loan

    def test_each_repayment_earns_straight_away(self):
        from commissions.services.commission_service import interest_paid_to_date
        loan = self._assigned_loan()
        first = self._repay(loan, "3000")
        c = self._interest().get()
        self.assertEqual((c.staff, c.loan, c.ledger_entry, c.referred_member), (self.officer, loan, first, self.member))
        self.assertEqual(c.status, Commission.Status.PENDING)   # owed to them now, no month-end wait
        self.assertGreater(c.base_amount, 0)
        self.assertEqual(c.base_amount, interest_paid_to_date(loan))
        self.assertEqual(c.amount, (c.base_amount * D("0.10")).quantize(D("0.01")))

        self._repay(loan, loan.outstanding_balance)
        self.assertEqual(self._interest().count(), 2)
        total_interest = interest_paid_to_date(loan)
        self.assertEqual(sum(x.base_amount for x in self._interest()), total_interest)
        self.assertEqual(CommissionService.totals(Commission.objects.filter(staff=self.officer))["interest"],
                         sum(x.amount for x in self._interest()))

    def test_switched_off_earns_nothing(self):
        self.gov.interest_commission_enabled = False
        self.gov.save()
        loan = self._assigned_loan()
        self._repay(loan, "3000")
        self.assertFalse(self._interest().exists())

    def test_switched_on_mid_loan_counts_only_new_payments(self):
        from commissions.services.commission_service import interest_paid_to_date
        self.gov.interest_commission_enabled = False
        self.gov.save()
        loan = self._assigned_loan()
        self._repay(loan, "3000")
        before = interest_paid_to_date(loan)

        self.gov.interest_commission_enabled = True
        self.gov.save()
        self._repay(loan, "3000")
        self.assertEqual(self._interest().get().base_amount, interest_paid_to_date(loan) - before)

    def test_imported_repayments_earn_nothing(self):
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.services.repayment_schedule_service import LoanScheduleService
        loan = self._assigned_loan()
        LoanScheduleService.allocate_payment(loan=loan, amount=D("3000"))
        GeneralLedgerService.record_repayment(member=self.member, loan=loan, amount=D("3000"),
                                              ledger_origin="bulk_import", notify=False)
        self.assertFalse(self._interest().exists())

    def test_reversed_repayment_cancels_it_and_paying_again_earns_once(self):
        from finance.models.reconciliation import ReconciliationAction
        from finance.services import reconciliation_service as recon
        loan = self._assigned_loan()
        entry = self._repay(loan, "3000")
        earned = self._interest().get()

        recon.request_action(kind=ReconciliationAction.Kind.REVERSE_REPAYMENT, ledger_entry=entry, amount=None,
                             reason="wrong client", requested_by=self.admin)
        earned.refresh_from_db()
        self.assertEqual(earned.status, Commission.Status.REVERSED)

        loan.refresh_from_db()
        self._repay(loan, "3000")
        live = self._interest().exclude(status=Commission.Status.REVERSED).get()
        self.assertEqual(live.base_amount, earned.base_amount)

    def test_failure_never_blocks_the_repayment(self):
        loan = self._assigned_loan()
        with mock.patch.object(CommissionService, "accrue_interest", side_effect=RuntimeError("boom")):
            entry = self._repay(loan, "3000")
        self.assertIsNotNone(entry.pk)
        self.assertFalse(self._interest().exists())

    def test_percent_over_100_rejected(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        ser = GovernanceSettingsSerializer(self.gov, data={"interest_commission_percent": "150"}, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("interest_commission_percent", ser.errors)
