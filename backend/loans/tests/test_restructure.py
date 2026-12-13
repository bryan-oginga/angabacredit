"""
Loan restructure (loans.services.restructure_service): same loan, a new repayment plan for what's still owed.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum

from finance.models.accounting import JournalLine, LedgerSettings
from finance.services import accounting_service as acc
from finance.services.general_ledger_service import GeneralLedgerService
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.services import restructure_service as rs
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from loans.services.repayment_schedule_service import LoanScheduleService
from settings.utils import tenant_localdate


class RestructureTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Re", last_name="Admin", phone_number="+254700000290",
            email="restructure.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Re", last_name="Borrower", phone_number="+254700000291"),
            credit_score=90, loan_limit=Decimal("100000.00"),
        )
        self.product = LoanProduct.objects.create(
            name="P", interest_rate=Decimal("30.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"), min_amount=Decimal("100"),
            minimum_credit_score=0,
        )
        self.today = tenant_localdate()
        self.first = self.today + timedelta(days=10)

    def _loan(self, days_ago=60):
        """10,000 at 30%: 4 weekly instalments of 3,250 (2,500 principal + 750 interest)."""
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal("10000"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=(self.today - timedelta(days=days_ago)).isoformat())
        loan.refresh_from_db()
        return loan

    def _repay(self, loan, amount):
        LoanScheduleService.allocate_payment(loan=loan, amount=Decimal(amount))
        GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=Decimal(amount), transaction_type="MANUAL_REPAYMENT",
            ledger_origin="manual_repayment", description="Manual repayment via CASH", notify=False)
        loan.refresh_from_db()

    def _terms(self, **kw):
        return {"installments": 4, "frequency": "monthly", "first_due_date": self.first,
                "interest_mode": "keep", "waive_penalties": False, "extra_rate": 0, **kw}

    def test_keep_respreads_the_balance(self):
        loan = self._loan()
        self._repay(loan, "4000")   # 3,250 + 750 into instalment 2
        loan = rs.restructure(loan, reason="Lost job", performed_by="a@b.c", **self._terms())
        self.assertEqual(loan.outstanding_balance, Decimal("9000.00"))
        self.assertEqual(loan.loan_status, "Active")
        self.assertEqual(loan.restructured_on, self.today)
        self.assertEqual(loan.maturity_action, "none")
        new = list(loan.repayment_schedule.filter(is_paid=False).order_by("due_date"))
        self.assertEqual([r.amount_due for r in new], [Decimal("2250.00")] * 4)
        self.assertEqual(new[0].due_date, self.first)
        self.assertEqual(loan.due_date, new[-1].due_date)
        # The partly paid instalment now asks for exactly what was paid on it.
        second = loan.repayment_schedule.get(installment_number=2)
        self.assertEqual((second.amount_due, second.amount_paid, second.is_paid),
                         (Decimal("750.00"), Decimal("750.00"), True))
        self.assertTrue(LoanAuditLog.objects.filter(loan=loan, event_type="restructured").exists())

    def test_waive_interest_and_extra_rate(self):
        loan = self._loan()
        p = rs.preview(loan, **self._terms(interest_mode="waive", extra_rate=10, installments=2))
        # 10,000 principal + 10% of it; the 3,000 interest is dropped.
        self.assertEqual(p["total"], "11000.00")
        self.assertEqual(p["waived_interest"], "3000.00")
        self.assertEqual([r["amount"] for r in p["schedule"]], ["5500.00", "5500.00"])

    def test_arrears_keeps_only_past_due_interest(self):
        loan = self._loan(days_ago=15)   # instalments 1-2 past due, 3-4 not yet
        p = rs.preview(loan, **self._terms(interest_mode="arrears"))
        self.assertEqual(p["kept_interest"], "1500.00")
        self.assertEqual(p["waived_interest"], "1500.00")

    def test_penalties_carried_or_waived(self):
        loan = self._loan()
        row = loan.repayment_schedule.order_by("installment_number").first()
        row.penalty_amount = Decimal("400.00")
        row.save()
        loan.apply_penalty(Decimal("400.00"))
        kept = rs.preview(loan, **self._terms())
        self.assertEqual((kept["penalty"], kept["total"]), ("400.00", "13400.00"))
        loan = rs.restructure(loan, **self._terms(waive_penalties=True))
        self.assertEqual(loan.outstanding_balance, Decimal("13000.00"))
        self.assertEqual(loan.loan_penalty, Decimal("0.00"))
        self.assertFalse(loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.PENALTY).exists())

    def test_carried_penalties_are_spread_over_the_plan(self):
        loan = self._loan()
        row = loan.repayment_schedule.order_by("installment_number").first()
        row.penalty_amount = Decimal("400.00")
        row.save()
        loan = rs.restructure(loan, **self._terms())
        new = list(loan.repayment_schedule.filter(is_paid=False).order_by("due_date"))
        self.assertEqual([r.penalty_amount for r in new], [Decimal("100.00")] * 4)
        self.assertEqual({r.amount_due + r.penalty_amount for r in new}, {Decimal("3350.00")})
        self.assertEqual(loan.outstanding_balance, Decimal("13400.00"))

    def test_zero_rated_bad_loan_spread_over_90_days(self):
        """The director's case: 15,500 principal, 25,500 owed with arrears, fees and penalties.
        Zero-rated: all of it spread over 90 days, and the loan never grows again."""
        from loans.services import charge_stop
        from loans.services.rollover_service import LoanRolloverService

        self.product.interest_rate = Decimal("40.00")
        self.product.save()
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal("15500"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=(self.today - timedelta(days=120)).isoformat())
        loan.refresh_from_db()
        # 15,500 + 6,200 interest = 21,700; plus 3,800 of penalties = 25,500.
        for row in loan.repayment_schedule.all():
            row.penalty_amount = Decimal("950.00")
            row.save()
        first = self.today + timedelta(days=1)
        loan = rs.restructure(loan, reason="Bad loan", **self._terms(
            installments=90, frequency="daily", first_due_date=first, freeze_charges=True))
        self.assertEqual(loan.outstanding_balance, Decimal("25500.00"))
        self.assertEqual(loan.due_date, first + timedelta(days=89))
        new = loan.repayment_schedule.filter(is_paid=False)
        self.assertEqual(new.count(), 90)
        self.assertEqual({r.amount_due + r.penalty_amount for r in new.exclude(pk=new.order_by("-due_date")[0].pk)},
                         {Decimal("283.33")})
        self.assertTrue(loan.charges_frozen and loan.penalty_waived)
        self.assertTrue(charge_stop.stopped(loan))
        with self.assertRaises(ValidationError):
            LoanRolloverService.rollover(loan, check_eligibility=False)
        with self.assertRaises(ValidationError):
            rs.preview(loan, **self._terms(extra_rate=5, freeze_charges=True))

    def test_monthly_dates_keep_the_day(self):
        self.assertEqual(rs._dates(date(2027, 1, 31), 3, "monthly"),
                         [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)])
        self.assertEqual(rs._dates(date(2027, 1, 1), 3, "weekly"),
                         [date(2027, 1, 1), date(2027, 1, 8), date(2027, 1, 15)])

    def test_refusals(self):
        loan = self._loan()
        for bad in ({"first_due_date": self.today}, {"installments": 0}, {"frequency": "yearly"},
                    {"interest_mode": "x"}, {"extra_rate": -1}):
            with self.assertRaises(ValidationError):
                rs.preview(loan, **self._terms(**bad))
        loan.loan_status = "Closed"
        loan.save()
        with self.assertRaises(ValidationError):
            rs.restructure(loan, **self._terms())

    def test_books_stay_right_through_the_new_plan(self):
        LedgerSettings.objects.create(pk=1, enabled=True)
        acc.seed_chart_of_accounts()
        loan = self._loan()
        self._repay(loan, "4000")
        loan = rs.restructure(loan, **self._terms(extra_rate=10))   # +750 interest on 7,500 principal
        for _ in range(4):
            due = loan.repayment_schedule.filter(is_paid=False).order_by("due_date").first()
            self._repay(loan, due.amount_due)
        self.assertEqual(loan.loan_status, "Closed")
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])
        self.assertEqual(acc._account_balance(acc.PRINCIPAL, loan=loan), Decimal("0.00"))
        # 3,000 original interest + 750 extra, all collected.
        self.assertEqual(acc._account_balance(acc.INTEREST, loan=loan), Decimal("-3750.00"))

    def test_daily_loan_unpaid_through_grace_keeps_its_end_date(self):
        """Town Credit tuk-tuk loan: 150 days, paid daily, client starts after a 10-day garage grace.
        The schedule began on day 1, so those 10 days ran up penalties. Restructure: penalties off,
        the rest re-spread daily to the same end date (the term counts from the day it was given)."""
        product = LoanProduct.objects.create(
            name="Tuk", interest_rate=Decimal("20.00"), loan_duration=150, installment_frequency=1,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("100"), minimum_credit_score=0)
        self.product = product
        loan = self._loan(days_ago=12)
        end = loan.due_date
        for row in loan.repayment_schedule.filter(due_date__lt=self.today):
            row.penalty_amount = Decimal("50.00")
            row.save()
            loan.apply_penalty(Decimal("50.00"))
        loan.refresh_from_db()
        owed_before = loan.outstanding_balance
        penalties = loan.loan_penalty
        self.assertGreater(penalties, 0)

        first = self.today + timedelta(days=1)
        n = (end - first).days + 1
        loan = rs.restructure(loan, **self._terms(installments=n, frequency="daily", first_due_date=first,
                                                  waive_penalties=True))
        self.assertEqual(loan.due_date, end)
        self.assertEqual(loan.loan_penalty, Decimal("0.00"))
        self.assertEqual(loan.outstanding_balance, owed_before - penalties)
        self.assertFalse(loan.repayment_schedule.filter(is_paid=False, due_date__lt=first).exists())
        self.assertEqual(loan.repayment_schedule.filter(is_paid=False).count(), n)
