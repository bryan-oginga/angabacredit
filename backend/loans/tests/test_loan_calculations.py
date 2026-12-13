# loans/tests/test_loan_calculations.py
"""
Coverage for the configurable loan-terms work:
  - interest_calculator: pure simple-vs-reducing-balance math (no DB).
  - LoanApplication._calculate_loan_details(): org fee toggles/defaults,
    interest method selection, NET vs FULL disbursement totals.
  - LoanApplication.clean(): the "allow multiple active loans" product toggle.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from insights.tests import _MigratedTenantTestCase
from loans.services import interest_calculator
from loans.models.loan_product import LoanProduct
from loans.models.loan_application import LoanApplication
from settings.models.financial_settings import FinancialSettings


class InterestCalculatorTests(SimpleTestCase):
    """Pure math — no database required."""

    def test_simple_yield(self):
        self.assertEqual(
            interest_calculator.simple_yield(Decimal("10000"), Decimal("20")),
            Decimal("2000.00"),
        )

    def test_reducing_balance_bullet_matches_simple(self):
        # A single installment can't "decline" within itself — reducing
        # balance must produce the exact same interest as simple for bullet loans.
        simple = interest_calculator.simple_yield(Decimal("10000"), Decimal("20"))
        reducing = interest_calculator.reducing_balance_yield(Decimal("10000"), Decimal("20"), 1)
        self.assertEqual(simple, reducing)

    def test_reducing_balance_installments_decline_and_sum_correctly(self):
        rows = interest_calculator.reducing_balance_installments(Decimal("10000"), Decimal("20"), 4)
        self.assertEqual(len(rows), 4)

        # Equal principal component each period.
        for principal_component, _ in rows:
            self.assertEqual(principal_component, Decimal("2500.00"))

        # Interest declines each period as the balance shrinks.
        interest_components = [interest for _, interest in rows]
        self.assertEqual(interest_components, sorted(interest_components, reverse=True))
        self.assertGreater(interest_components[0], interest_components[-1])

        # Principal components sum exactly to the original principal.
        total_principal = sum((p for p, _ in rows), Decimal("0.00"))
        self.assertEqual(total_principal, Decimal("10000.00"))

    def test_reducing_balance_yield_is_less_than_simple_for_multi_installment_loan(self):
        # Reducing balance charges interest on a shrinking balance, so its total
        # must always be <= the simple/flat total for the same nominal rate.
        simple = interest_calculator.simple_yield(Decimal("10000"), Decimal("20"))
        reducing = interest_calculator.reducing_balance_yield(Decimal("10000"), Decimal("20"), 4)
        self.assertLess(reducing, simple)


class LoanCalculationDetailsTests(_MigratedTenantTestCase):
    """
    _calculate_loan_details() only needs a real DB row for FinancialSettings —
    LoanApplication/LoanProduct are exercised as unsaved in-memory instances,
    since the method never queries them, only reads attributes.
    """

    def _product(self, **overrides):
        defaults = dict(
            name="Test Product",
            interest_rate=Decimal("20.00"),
            loan_duration=28,
            installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"),
            min_amount=Decimal("1000"),
            minimum_credit_score=0,
            legal_fee_rate=Decimal("0.00"),
            processing_fee=None,
            disbursement_type=LoanProduct.DisbursementType.NET,
        )
        defaults.update(overrides)
        product = LoanProduct(**defaults)
        # installments is normally derived in LoanProduct.save(); set it
        # directly since we deliberately never save this instance.
        product.installments = (
            1 if product.loan_type == LoanProduct.LoanType.BULLET
            else product.loan_duration // product.installment_frequency
        )
        return product

    def _loan(self, product, principal="10000", **overrides):
        defaults = dict(
            loan_product=product,
            principal_amount=Decimal(principal),
            interest_rate=product.interest_rate,
        )
        defaults.update(overrides)
        return LoanApplication(**defaults)

    def test_legal_fee_master_toggle_off_zeroes_the_fee(self):
        FinancialSettings.objects.create(legal_fee_enabled=False)
        product = self._product(legal_fee_rate=Decimal("5.00"))
        loan = self._loan(product)

        loan._calculate_loan_details()

        self.assertEqual(loan.legal_fee, Decimal("0.00"))

    def test_processing_fee_master_toggle_off_zeroes_the_fee(self):
        FinancialSettings.objects.create(processing_fee_enabled=False)
        product = self._product(processing_fee=Decimal("500.00"))
        loan = self._loan(product)

        loan._calculate_loan_details()

        self.assertEqual(loan.processing_fee, Decimal("0.00"))

    def test_legal_fee_falls_back_to_org_default_when_product_has_none(self):
        FinancialSettings.objects.create(legal_fee_enabled=True, default_legal_fee_rate=Decimal("3.00"))
        product = self._product(legal_fee_rate=Decimal("0.00"))
        loan = self._loan(product, principal="10000")

        loan._calculate_loan_details()

        self.assertEqual(loan.legal_fee, Decimal("300.00"))  # 3% of 10,000

    def test_simple_interest_method_matches_flat_formula(self):
        FinancialSettings.objects.create(
            interest_calculation_method=FinancialSettings.InterestCalculationMethod.SIMPLE,
        )
        product = self._product()
        loan = self._loan(product, principal="10000")

        loan._calculate_loan_details()

        self.assertEqual(loan.loan_yield, Decimal("2000.00"))  # 20% of 10,000

    def test_reducing_balance_method_yields_less_interest_than_simple(self):
        product = self._product()  # 4 installments (28 days / 7)

        FinancialSettings.objects.create(
            interest_calculation_method=FinancialSettings.InterestCalculationMethod.SIMPLE,
        )
        simple_loan = self._loan(product, principal="10000")
        simple_loan._calculate_loan_details()

        FinancialSettings.objects.all().delete()
        FinancialSettings.objects.create(
            interest_calculation_method=FinancialSettings.InterestCalculationMethod.REDUCING_BALANCE,
        )
        reducing_loan = self._loan(product, principal="10000")
        reducing_loan._calculate_loan_details()

        self.assertLess(reducing_loan.loan_yield, simple_loan.loan_yield)

    def test_full_disbursement_adds_fees_back_into_total_repayment(self):
        FinancialSettings.objects.create()
        product = self._product(
            disbursement_type=LoanProduct.DisbursementType.FULL,
            legal_fee_rate=Decimal("2.00"),
            processing_fee=Decimal("500.00"),
        )
        loan = self._loan(product, principal="10000")

        loan._calculate_loan_details()

        # FULL: client receives the full principal; fees are collected via repayment.
        self.assertEqual(loan.disbursement_amount, Decimal("10000.00"))
        self.assertEqual(
            loan.total_repayment,
            loan.principal_amount + loan.loan_yield + loan.processing_fee + loan.legal_fee,
        )

    def test_net_disbursement_withholds_fees_upfront(self):
        FinancialSettings.objects.create()
        product = self._product(
            disbursement_type=LoanProduct.DisbursementType.NET,
            legal_fee_rate=Decimal("2.00"),
            processing_fee=Decimal("500.00"),
        )
        loan = self._loan(product, principal="10000")

        loan._calculate_loan_details()

        expected_disbursement = loan.principal_amount - loan.processing_fee - loan.legal_fee
        self.assertEqual(loan.disbursement_amount, expected_disbursement)
        self.assertEqual(loan.total_repayment, loan.principal_amount + loan.loan_yield)


class MultipleActiveLoansConflictTests(_MigratedTenantTestCase):
    """
    LoanApplication.clean(): the multi-active-loan guard is skipped entirely
    when the loan being APPLIED FOR uses a product with
    allow_multiple_active_loans=True — regardless of what product the
    member's existing active loan is under.
    """

    def _member(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        tenant_user = TenantUser.objects.create_member(
            first_name="Jane",
            last_name="Doe",
            phone_number="+254700000001",
        )
        return Member.objects.create(
            tenant_user=tenant_user,
            credit_score=90,
            loan_limit=Decimal("1000000.00"),
            is_activated=True,
        )

    def _product(self, allow_multiple=False):
        return LoanProduct.objects.create(
            name="Test Product",
            interest_rate=Decimal("20.00"),
            loan_duration=28,
            installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"),
            min_amount=Decimal("1000"),
            minimum_credit_score=0,
            allow_multiple_active_loans=allow_multiple,
        )

    def test_second_loan_blocked_when_product_does_not_allow_multiple(self):
        member = self._member()
        product_a = self._product(allow_multiple=False)
        product_b = self._product(allow_multiple=False)

        LoanApplication.objects.create(
            applicant=member, loan_product=product_a, principal_amount=Decimal("5000"),
        )

        with self.assertRaises(ValidationError):
            LoanApplication.objects.create(
                applicant=member, loan_product=product_b, principal_amount=Decimal("5000"),
            )

    def test_second_loan_allowed_when_new_products_toggle_is_on(self):
        # The policy is organisation-wide now (GovernanceSettings), not
        # per-product — LoanProduct.allow_multiple_active_loans is no longer read.
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})

        member = self._member()
        product_a = self._product(allow_multiple=False)
        product_b = self._product(allow_multiple=True)

        LoanApplication.objects.create(
            applicant=member, loan_product=product_a, principal_amount=Decimal("5000"),
        )

        # Should not raise — the organisation allows concurrent loans.
        second = LoanApplication.objects.create(
            applicant=member, loan_product=product_b, principal_amount=Decimal("5000"),
        )
        self.assertIsNotNone(second.pk)
