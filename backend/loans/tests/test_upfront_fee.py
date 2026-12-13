# loans/tests/test_upfront_fee.py
"""
Processing fee paid before disbursement (Town Credit): 10%, minimum 500, paid
to the paybill before the loan goes out, full principal paid out, the fee
never in the installments — and booked as Fee Income when the loan is disbursed.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

from finance.models.accounting import JournalLine
from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.services import accounting_service as acc
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import upfront_fee
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService


class UpfrontFeeTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from settings.models.financial_settings import FinancialSettings
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Fee", last_name="Admin", phone_number="+254700000290",
            email="fee.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Fee", last_name="Borrower", phone_number="+254700000291",
            ),
            credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        FinancialSettings.objects.update_or_create(id=1, defaults={"processing_fee_enabled": True,
                                                                   "loan_processing_fee": Decimal("0")})
        self.product = LoanProduct.objects.create(
            name="Biashara", interest_rate=Decimal("27.00"), loan_duration=30, installment_frequency=1,
            installments=30, loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("100"), minimum_credit_score=0, legal_fee_rate=Decimal("0"),
            processing_fee=Decimal("0"), processing_fee_rate=Decimal("10"), processing_fee_min=Decimal("500"),
            disbursement_type=LoanProduct.DisbursementType.FULL,
            fee_placement=LoanProduct.FeePlacement.UPFRONT,
        )

    def _loan(self, principal="3000"):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal(principal))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        return loan

    def _disburse(self, loan, **kw):
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat(), **kw)
        loan.refresh_from_db()
        return loan

    def test_minimum_and_fee_kept_out_of_the_loan(self):
        small, big = self._loan("3000"), self._loan("8000")
        self.assertEqual((small.processing_fee, big.processing_fee), (Decimal("500.00"), Decimal("800.00")))
        # Full payout, and the client repays principal + 27% only — no fee in the total.
        self.assertEqual(small.total_repayment, Decimal("3810.00"))
        self.assertEqual(small.disbursement_amount, Decimal("3000.00"))

    def test_disbursement_waits_for_the_fee_unless_overridden(self):
        loan = self._loan()
        with self.assertRaisesMessage(ValidationError, "Processing fee not paid: KES 0.00 of 500.00"):
            self._disburse(loan)
        self._disburse(loan, allow_unpaid_fee=True)
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_paid_fee_becomes_fee_income_and_extra_goes_to_the_loan(self):
        acc.enable_for_new_tenant()
        loan = self._loan()
        upfront_fee.record_payment(loan, Decimal("600"), receipt="QWE123", method="MPESA", source="manual")
        held = JournalLine.objects.filter(account__code=acc.WALLET, entry__source_type="upfront_fee")
        self.assertEqual(sum(l.credit for l in held), Decimal("600.00"))

        with self.captureOnCommitCallbacks(execute=True):
            loan = self._disburse(loan)
        loan.refresh_from_db()
        fee = JournalLine.objects.filter(account__code=acc.FEE, entry__source_type="upfront_fee")
        self.assertEqual(sum(l.credit for l in fee), Decimal("500.00"))
        self.assertTrue(all(p.settled_at for p in loan.upfront_fee_payments.all()))
        # 100 above the fee went to the loan as a repayment.
        self.assertEqual(loan.outstanding_balance, Decimal("3710.00"))
        # Fee-only installments never appear.
        self.assertFalse(loan.repayment_schedule.filter(row_type="fee").exists())
        # Settling again changes nothing.
        upfront_fee.settle(loan)
        self.assertEqual(JournalLine.objects.filter(account__code=acc.FEE, entry__source_type="upfront_fee").count(), 1)

    def test_paybill_payment_before_disbursement_is_tied_to_the_waiting_loan(self):
        loan = self._loan()
        c2b = MpesaC2BTransaction.objects.create(
            trans_id="UKX1A2B3C4", transaction_type="Pay Bill", trans_amount=Decimal("500"),
            trans_time=timezone.now(), business_short_code="4329031", bill_ref_number="0700000291",
            msisdn="254700000291",
        )
        self.assertTrue(upfront_fee.match_c2b(c2b))
        status = upfront_fee.status(loan)
        self.assertTrue(status["paid"])
        self.assertEqual(status["payments"][0]["receipt"], "UKX1A2B3C4")
        # Fully paid → a second payment isn't taken as a fee.
        c2b2 = MpesaC2BTransaction.objects.create(
            trans_id="UKX1A2B3C5", transaction_type="Pay Bill", trans_amount=Decimal("300"),
            trans_time=timezone.now(), business_short_code="4329031", bill_ref_number="0700000291",
            msisdn="254700000291",
        )
        self.assertFalse(upfront_fee.match_c2b(c2b2))
        self._disburse(loan)   # no override needed

    def test_cannot_record_on_a_disbursed_loan_or_reuse_a_receipt(self):
        loan = self._loan()
        upfront_fee.record_payment(loan, Decimal("500"), receipt="R1")
        with self.assertRaisesMessage(ValidationError, "already recorded"):
            upfront_fee.record_payment(loan, Decimal("500"), receipt="R1")
        self._disburse(loan)
        with self.assertRaisesMessage(ValidationError, "already disbursed"):
            upfront_fee.record_payment(loan, Decimal("100"), receipt="R2")
