# loans/tests/test_net_disbursement.py
"""
Net disbursement per product: each charge (processing fee, legal fee,
interest) is either withheld from the payout or added to what the client
repays. Plus a per-loan term on products on the original rules.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError

from finance.models.accounting import LedgerSettings
from finance.services import accounting_service as acc
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from settings.models.financial_settings import FinancialSettings


class NetDisbursementTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Net", last_name="Admin", phone_number="+254700000090",
            email="net.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Net", last_name="Borrower", phone_number="+254700000091",
            ),
            credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        # These tests are about how fees are charged, so the fee switches must be on
        # (no saved settings means fees are off).
        FinancialSettings.objects.update_or_create(
            id=1, defaults={"processing_fee_enabled": True, "legal_fee_enabled": True, "rollover_enabled": True})

    def _product(self, **kw):
        defaults = dict(
            name="P", interest_rate=Decimal("30.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("10000000"), min_amount=Decimal("100"),
            minimum_credit_score=0, legal_fee_rate=Decimal("4.00"), processing_fee=Decimal("500.00"),
        )
        defaults.update(kw)
        return LoanProduct.objects.create(**defaults)

    def _disburse(self, product, principal="10000", **loan_kw):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal(principal), **loan_kw)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat())
        loan.refresh_from_db()
        return loan, list(loan.repayment_schedule.order_by("installment_number"))

    def test_default_net_product_unchanged(self):
        loan, rows = self._disburse(self._product())
        self.assertEqual(loan.disbursement_amount, Decimal("9100.00"))      # 10,000 − 500 − 400
        self.assertEqual(loan.total_repayment, Decimal("13000.00"))          # principal + interest
        self.assertEqual(loan.interest_withheld, Decimal("0.00"))
        self.assertEqual(sum(r.amount_due for r in rows), Decimal("13000.00"))

    def test_no_saved_fee_settings_means_no_fees(self):
        # A new workspace that never saved Settings → Financial must not fall
        # back to a built-in KSh 500 processing fee.
        FinancialSettings.objects.all().delete()
        loan, _ = self._disburse(self._product())
        self.assertEqual(loan.processing_fee, Decimal("0.00"))
        self.assertEqual(loan.legal_fee, Decimal("0.00"))
        self.assertEqual(loan.disbursement_amount, Decimal("10000.00"))

    def test_interest_deducted_upfront(self):
        product = self._product(deduct_interest=True, deduct_processing_fee=False, deduct_legal_fee=False,
                                legal_fee_rate=Decimal("0"), processing_fee=Decimal("0"))
        loan, rows = self._disburse(product)
        self.assertEqual(loan.disbursement_amount, Decimal("7000.00"))      # 10,000 − 3,000 interest
        self.assertEqual(loan.interest_withheld, Decimal("3000.00"))
        self.assertEqual(loan.loan_yield, Decimal("3000.00"))               # still earned, for reports
        self.assertEqual(loan.total_repayment, Decimal("10000.00"))
        self.assertEqual([r.amount_due for r in rows], [Decimal("2500.00")] * 4)

    def test_mixed_withheld_and_repaid_charges(self):
        product = self._product(deduct_processing_fee=True, deduct_legal_fee=False)
        loan, rows = self._disburse(product)
        self.assertEqual(loan.disbursement_amount, Decimal("9500.00"))      # only processing withheld
        self.assertEqual(loan.total_repayment, Decimal("13400.00"))          # + interest + legal fee
        self.assertEqual(sum(r.amount_due for r in rows), Decimal("13400.00"))

    def test_full_ignores_deduction_choices(self):
        product = self._product(disbursement_type=LoanProduct.DisbursementType.FULL, deduct_interest=True)
        loan, _ = self._disburse(product)
        self.assertEqual(loan.disbursement_amount, Decimal("10000.00"))
        self.assertEqual(loan.interest_withheld, Decimal("0.00"))
        self.assertEqual(loan.total_repayment, Decimal("13900.00"))

    def test_books_interest_withheld_as_interest_income(self):
        LedgerSettings.objects.create(pk=1, enabled=True)
        acc.seed_chart_of_accounts()
        product = self._product(deduct_interest=True)                        # + both fees withheld
        loan, rows = self._disburse(product)
        self.assertEqual(loan.disbursement_amount, Decimal("6100.00"))
        # Balances are debit − credit, so income shows as negative.
        self.assertEqual(acc._account_balance(acc.INTEREST, loan=loan), Decimal("-3000.00"))
        self.assertEqual(acc._account_balance(acc.FEE, loan=loan), Decimal("-900.00"))
        self.assertTrue(all(r.interest_due == 0 for r in rows))

    def test_rollover_charges_interest_it_could_not_withhold(self):
        from loans.services.rollover_service import LoanRolloverService
        product = self._product(deduct_interest=True, deduct_processing_fee=False, deduct_legal_fee=False,
                                legal_fee_rate=Decimal("0"), processing_fee=Decimal("0"))
        loan, _ = self._disburse(product)                                   # repays 10,000
        self.member.rollover_eligible = True
        self.member.save()
        new_loan = LoanRolloverService.rollover(loan, performed_by="test")
        # New principal 10,000 at 30%: nothing paid out to take the interest from.
        self.assertEqual(new_loan.interest_withheld, Decimal("0.00"))
        self.assertEqual(new_loan.total_repayment, Decimal("13000.00"))
        self.assertEqual(sum(r.amount_due for r in new_loan.repayment_schedule.all()), Decimal("13000.00"))

    def test_rollover_refused_when_switched_off(self):
        from django.core.exceptions import ValidationError
        from loans.services.rollover_service import LoanRolloverService
        loan, _ = self._disburse(self._product())
        self.member.rollover_eligible = True
        self.member.save()
        FinancialSettings.objects.filter(id=1).update(rollover_enabled=False)
        with self.assertRaises(ValidationError):
            LoanRolloverService.rollover(loan, performed_by="test")

    # ── Per-loan term on original-rules products ─────────────────────────────

    def test_term_override_on_original_rules_product(self):
        loan, rows = self._disburse(self._product(), term_override=56)
        self.assertEqual(len(rows), 8)                                       # 56 days / weekly
        self.assertEqual(loan.due_date, date(2026, 1, 31) + timedelta(days=56))
        self.assertEqual(loan.term_label, "2 Months")                       # 56 is a preset duration

    def test_term_shorter_than_one_cycle_rejected(self):
        product = self._product()
        self.assertIn("term_override", product.per_loan_errors(term=5))
        self.assertEqual(product.per_loan_errors(term=14), {})
        with self.assertRaises(ValidationError):
            product.with_term(5)
