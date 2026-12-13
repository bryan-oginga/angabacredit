"""
Daily interest (LoanProduct.daily_interest): Coffers Credit's salary advance —
17% a month, charged by the days the client keeps the money, at least 15
days' interest, Ksh 1,000 admin fee off the payout.

Ksh 10,000 over 30 days: 1,700 interest on the schedule (56.67 a day).
Repaying early costs only the days used, and the payment that covers that
amount closes the loan by itself, with no staff action.
"""
from datetime import datetime, timedelta
from decimal import Decimal as D

from django.utils import timezone

from insights.tests import _MigratedTenantTestCase
from loans.api.serializers.loan_product_serializer import AddLoanProductSerializer
from loans.models import LoanApplication, LoanSettlement
from loans.services import settlement_service as svc
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService

SALARY = dict(
    name="Salary Advance", interest_rate="17", interest_rate_period="month", interest_method="flat",
    repayment_cycle="lump_sum", term_unit="days", loan_duration=30, min_amount="1000", max_amount="100000",
    minimum_credit_score=0, legal_fee_rate="0", processing_fee_fixed="0", processing_fee_rate="0",
    disbursement_type="net", deduct_processing_fee=True, deduct_interest=False,
    charges=[{"name": "Admin fee", "type": "fixed", "value": "1000", "frequency": "once", "recovery": "deduct"}],
    daily_interest=True, min_interest_days=15,
)


class _DailyFixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Daily", last_name="Admin", phone_number="+254700000400",
            email="daily.admin@example.com", password="TestPass123!")
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Wanjiru", last_name="Kamau",
                                                         phone_number="+254700000401"),
            credit_score=90, loan_limit=D("100000"), is_activated=True)
        s = AddLoanProductSerializer(data=SALARY)
        self.assertTrue(s.is_valid(), s.errors)
        self.product = s.save()

    def disburse(self, principal="10000"):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D(principal))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        from finance.services.accounting_service import ensure_components
        from settings.utils import tenant_localdate
        ensure_components(loan)
        self.start = tenant_localdate(loan.disbursement_date)
        return loan

    def day(self, n):
        return self.start + timedelta(days=n)

    def pay(self, loan, amount, on):
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.services.repayment_schedule_service import LoanScheduleService
        amount = D(str(amount))
        LoanScheduleService.allocate_payment(loan=loan, amount=amount, payment_date=on)
        GeneralLedgerService.record_repayment(
            member=self.member, loan=loan, amount=amount, ledger_origin="manual_repayment", notify=False,
            transaction_date=timezone.make_aware(datetime.combine(on, datetime.min.time())))
        loan.refresh_from_db()
        return loan


class DailyInterestTests(_DailyFixture):

    def test_schedule_shows_the_full_term(self):
        loan = self.disburse()
        rows = list(loan.repayment_schedule.all())
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].principal_due, rows[0].interest_due), (D("10000.00"), D("1700.00")))
        self.assertEqual((rows[0].due_date - self.start).days, 30)
        self.assertEqual(loan.net_disbursement, D("9000.00"))          # admin fee off the payout

    def test_quote_charges_the_days_kept(self):
        loan = self.disburse()
        q = svc.quote(loan, self.day(20))
        self.assertEqual((q["principal"], q["interest"], q["total"]), ("10000.00", "1133.33", "11133.33"))
        self.assertEqual(q["interest_waived"], "566.67")

    def test_minimum_days(self):
        loan = self.disburse()
        for n in (0, 1, 5, 15):
            self.assertEqual(svc.quote(loan, self.day(n))["interest"], "850.00", n)    # 15 days × 56.67
        self.assertEqual(svc.quote(loan, self.day(16))["interest"], "906.67")

    def test_paying_early_closes_the_loan_by_itself(self):
        loan = self.pay(self.disburse(), "10850", self.day(5))
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(loan.outstanding_balance, D("0.00"))
        self.assertEqual(loan.loan_yield, D("850.00"))
        s = LoanSettlement.objects.get(loan=loan)
        self.assertEqual((s.status, s.settle_on), (LoanSettlement.Status.PAID, self.day(5)))

    def test_paying_more_than_owed_closes_it_and_leaves_an_overpayment(self):
        loan = self.pay(self.disburse(), "11200", self.day(20))
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(loan.loan_yield, D("1133.33"))

    def test_part_payment_does_not_settle(self):
        loan = self.pay(self.disburse(), "3000", self.day(3))
        self.assertEqual(loan.loan_status, "Active")
        self.assertFalse(LoanSettlement.objects.filter(loan=loan).exists())
        self.assertEqual(loan.outstanding_balance, D("8700.00"))

    def test_part_payment_then_the_rest_charges_the_days_once(self):
        loan = self.pay(self.disburse(), "3000", self.day(3))
        q = svc.quote(loan, self.day(20))
        self.assertEqual(q["total"], "8133.33")           # 10,000 + 1,133.33 − 3,000
        loan = self.pay(loan, "8133.33", self.day(20))
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(loan.loan_yield, D("1133.33"))

    def test_interest_paid_ahead_counts_as_principal(self):
        # 1,000 paid on day 2 all goes to interest; the 15-day minimum only earns 850.
        loan = self.pay(self.disburse(), "1000", self.day(2))
        q = svc.quote(loan, self.day(10))
        self.assertEqual((q["interest"], q["principal"], q["total"]), ("0.00", "9850.00", "9850.00"))
        loan = self.pay(loan, "9850", self.day(10))
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(loan.loan_yield, D("850.00"))
        rows = list(loan.repayment_schedule.all())
        self.assertEqual(sum(r.principal_due for r in rows), D("10000.00"))
        self.assertEqual(sum(r.interest_due for r in rows), D("850.00"))

    def test_from_the_due_date_the_full_interest_is_owed(self):
        loan = self.disburse()
        self.assertEqual(svc.quote(loan, self.day(30))["total"], "11700.00")
        loan = self.pay(loan, "11700", self.day(30))
        self.assertEqual(loan.loan_status, "Closed")
        self.assertFalse(LoanSettlement.objects.filter(loan=loan).exists())
        self.assertEqual(loan.loan_yield, D("1700.00"))

    def test_count_release_day_counts_one_more_day(self):
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        GovernanceSettings.objects.filter(pk=gov.pk).update(count_release_day=True)
        loan = self.disburse()
        row = loan.repayment_schedule.get()
        schedule_days = (row.due_date - self.start).days                          # 29: the release day is day 1
        q = svc.quote(loan, self.day(19))                                          # the 20th day
        self.assertEqual(q["interest"], str((row.interest_due * 20 / schedule_days).quantize(D("0.01"))))
        self.assertEqual(q["lines"][0]["interest_days"], 20)
        self.assertEqual(q["interest"], "1133.33")                                 # still 17% / 30 a day

    def test_staff_can_still_quote_without_a_rebate(self):
        loan = self.disburse()
        self.assertEqual(svc.quote(loan, self.day(5), "all")["interest"], "1700.00")


class OtherProductsTests(_DailyFixture):

    def test_regular_lump_sum_product_is_unchanged(self):
        self.product.daily_interest, self.product.min_interest_days = False, None
        self.product.save()
        loan = self.pay(self.disburse(), "10850", self.day(5))
        self.assertEqual(loan.loan_status, "Active")                # no automatic settlement
        self.assertFalse(LoanSettlement.objects.filter(loan=loan).exists())
        self.assertEqual(svc.quote(loan, self.day(5))["interest"], "0.00")   # paid interest first; prorata as before


class ProductValidationTests(_MigratedTenantTestCase):

    def test_daily_interest_needs_a_lump_sum_loan(self):
        s = AddLoanProductSerializer(data={**SALARY, "repayment_cycle": "weekly"})
        self.assertFalse(s.is_valid())
        self.assertIn("daily_interest", s.errors)

    def test_minimum_days_need_daily_interest(self):
        s = AddLoanProductSerializer(data={**SALARY, "daily_interest": False})
        self.assertFalse(s.is_valid())
        self.assertIn("min_interest_days", s.errors)
