"""
Early settlement, checked against Loandisk: loan #1000005 on the trial account
— 90,000 over 3 months at 4%/month flat with a 1.5% fee spread (34,050 a
month), first installment paid on 24/09, settled on 10/10 pro-rata for
62,160 (60,000 principal + 1,920 interest + 240 fees).
"""
from datetime import date, datetime
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.utils import timezone

from insights.tests import _MigratedTenantTestCase
from loans.models import LoanApplication, LoanProduct, LoanRepaymentSchedule, LoanSettlement
from loans.services import settlement_service as svc


class SettlementTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Samuel", last_name="Mwangi",
                                                         phone_number="+254755345605"),
            credit_score=90, loan_limit=D("1000000"), is_activated=True)
        self.product = LoanProduct.objects.create(
            name="School Fees Loan", interest_rate=D("4"), loan_duration=3, installment_frequency=30,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("500000"), min_amount=D("1000"),
            minimum_credit_score=0, legal_fee_rate=D("0"), processing_fee=D("0"),
            settlement_interest_mode="prorata", settlement_fee_mode="prorata")
        released = timezone.make_aware(datetime(2026, 8, 24, 12))
        self.loan = LoanApplication(
            application_ref="1000005", applicant=self.member, loan_product=self.product,
            principal_amount=D("90000"), interest_rate=D("4"), loan_yield=D("10800"), processing_fee=D("1350"),
            total_repayment=D("102150"), outstanding_balance=D("102150"), net_disbursement=D("90000"),
            loan_status="Active", approval_date=released, disbursement_date=released)
        self.loan.save(skip_conflict_check=True)
        for n, due in enumerate([date(2026, 9, 24), date(2026, 10, 24), date(2026, 11, 24)], start=1):
            LoanRepaymentSchedule.objects.create(
                loan=self.loan, installment_number=n, due_date=due, amount_due=D("34050"),
                principal_due=D("30000"), interest_due=D("3600"), fee_due=D("450"))
        self.pay(D("34050"), date(2026, 9, 24))

    def pay(self, amount, on):
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.services.repayment_schedule_service import LoanScheduleService
        LoanScheduleService.allocate_payment(loan=self.loan, amount=amount, payment_date=on)
        GeneralLedgerService.record_repayment(member=self.member, loan=self.loan, amount=amount,
                                              transaction_date=timezone.make_aware(datetime.combine(on, datetime.min.time())),
                                              ledger_origin="manual_repayment", notify=False)
        self.loan.refresh_from_db()

    def test_prorata_quote_matches_loandisk(self):
        q = svc.quote(self.loan, date(2026, 10, 10))
        self.assertEqual((q["principal"], q["interest"], q["fees"], q["total"]),
                         ("60000.00", "1920.00", "240.00", "62160.00"))
        # Loandisk's totals went from 10,800 interest / 1,350 fees to 5,520 / 690.
        self.assertEqual((q["interest_waived"], q["fees_waived"]), ("5280.00", "660.00"))

    def test_modes(self):
        on = date(2026, 10, 10)
        totals = {m: svc.quote(self.loan, on, m, m)["total"] for m in svc.MODES}
        self.assertEqual(totals, {"prorata": "62160.00", "next": "64050.00", "last": "60000.00", "all": "68100.00"})

    def test_overdue_installments_are_paid_in_full(self):
        # Settling on 30/10: the 24/10 installment is overdue (34,050 in full) + the 24/11 period pro-rata.
        q = svc.quote(self.loan, date(2026, 10, 30))
        self.assertEqual(q["principal"], "60000.00")
        self.assertEqual(q["interest"], str((D("3600") + (D("3600") * 6 / 31)).quantize(D("0.01"))))

    def test_apply_then_pay_closes_the_loan(self):
        s = svc.apply(self.loan, date(2026, 10, 10), performed_by="test")
        self.loan.refresh_from_db()
        rows = list(self.loan.repayment_schedule.order_by("due_date"))
        self.assertEqual([(r.row_type, r.total_due) for r in rows],
                         [("installment", D("34050.00")), ("settlement", D("62160.00"))])
        self.assertEqual(self.loan.outstanding_balance, D("62160.00"))
        self.assertEqual((self.loan.loan_yield, self.loan.total_repayment), (D("5520.00"), D("96210.00")))
        with self.assertRaises(ValidationError):
            svc.apply(self.loan, date(2026, 10, 10))                 # one at a time
        self.pay(D("62160"), date(2026, 10, 10))
        self.assertEqual(self.loan.loan_status, "Closed")
        s.refresh_from_db()
        self.assertEqual(s.status, LoanSettlement.Status.PAID)

    def test_cancel_restores_the_schedule(self):
        s = svc.apply(self.loan, date(2026, 10, 10))
        svc.cancel(s)
        self.loan.refresh_from_db()
        rows = list(self.loan.repayment_schedule.order_by("due_date"))
        self.assertEqual([(r.due_date, r.total_due, r.is_paid) for r in rows],
                         [(date(2026, 9, 24), D("34050.00"), True), (date(2026, 10, 24), D("34050.00"), False),
                          (date(2026, 11, 24), D("34050.00"), False)])
        self.assertEqual(self.loan.outstanding_balance, D("68100.00"))
        self.assertEqual((self.loan.loan_yield, self.loan.total_repayment), (D("10800.00"), D("102150.00")))

    def test_partly_paid_future_installment(self):
        # 10,000 paid ahead on the 24/10 installment, then settle on 10/10.
        self.pay(D("10000"), date(2026, 10, 5))
        q = svc.quote(self.loan, date(2026, 10, 10))
        # 10,000 paid fee 450 → interest 3,600 → principal 5,950 of that installment.
        self.assertEqual(q["principal"], "54050.00")
        svc.apply(self.loan, date(2026, 10, 10))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.outstanding_balance, D(q["total"]))
