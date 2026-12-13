# loans/tests/test_processing_fee_type.py
"""
The organization's default processing fee can be a flat amount or a % of
principal (Settings → Financial). A product's own flat fee or rate still wins.
"""
from decimal import Decimal

from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct


class ProcessingFeeTypeTests(_MigratedTenantTestCase):

    def setUp(self):
        from settings.models.financial_settings import FinancialSettings
        self.fs, _ = FinancialSettings.objects.update_or_create(id=1, defaults={
            "processing_fee_enabled": True,
            "loan_processing_fee": Decimal("2"),
            "loan_processing_fee_type": FinancialSettings.ProcessingFeeType.PERCENT,
        })

    def _fee(self, principal="10000", **product_fees):
        product = LoanProduct(
            name="Fee Type", interest_rate=Decimal("10"), loan_duration=30, installment_frequency=30,
            installments=1, loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("100"), minimum_credit_score=0, legal_fee_rate=Decimal("0"), **product_fees,
        )
        return LoanApplication(loan_product=product)._get_processing_fee(Decimal(principal))

    def test_org_percent_applies_when_product_sets_nothing(self):
        self.assertEqual(self._fee(), Decimal("200.00"))

    def test_org_percent_respects_product_minimum(self):
        self.assertEqual(self._fee("1000", processing_fee_min=Decimal("100")), Decimal("100.00"))

    def test_product_flat_fee_overrides_org_percent(self):
        self.assertEqual(self._fee(processing_fee=Decimal("750")), Decimal("750.00"))

    def test_product_rate_overrides_org_percent(self):
        self.assertEqual(self._fee(processing_fee_rate=Decimal("5")), Decimal("500.00"))

    def test_org_flat_unchanged(self):
        self.fs.loan_processing_fee_type = self.fs.ProcessingFeeType.FLAT
        self.fs.loan_processing_fee = Decimal("500")
        self.fs.save()
        self.assertEqual(self._fee(), Decimal("500.00"))
        # Existing behaviour: org flat fee + product's % when the product has no flat fee.
        self.assertEqual(self._fee(processing_fee_rate=Decimal("1")), Decimal("600.00"))

    def test_master_switch_off_charges_nothing(self):
        self.fs.processing_fee_enabled = False
        self.fs.save()
        self.assertEqual(self._fee(), Decimal("0.00"))
