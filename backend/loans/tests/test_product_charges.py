# loans/tests/test_product_charges.py
"""
Charges set on a loan product (LoanProduct.charges), e.g. a risk-sharing fee
of KSh 30 a day: priced over the term, spread over the installments or taken
off the payout.
"""
from datetime import date
from decimal import Decimal

from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from loans.services.product_charges import validate_product_charges

RISK = {"name": "Risk sharing fee", "type": "fixed", "value": "30", "frequency": "daily", "recovery": "installment"}


class ProductChargeTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        from settings.models.governance_settings import GovernanceSettings

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Charge", last_name="Admin", phone_number="+254700000190",
            email="charge.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Charge", last_name="Borrower", phone_number="+254700000191",
            ),
            credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})

    def _product(self, charges, **kw):
        # 30 daily installments of 255 on 6,000 at 27.5% (no processing / legal fee).
        defaults = dict(
            name="Daily", interest_rate=Decimal("27.50"), loan_duration=30, installment_frequency=1,
            installments=30, loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("100"), minimum_credit_score=0, legal_fee_rate=Decimal("0"),
            charges=validate_product_charges(charges),
        )
        defaults.update(kw)
        return LoanProduct.objects.create(**defaults)

    def _disburse(self, product, principal="6000"):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal(principal))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat())
        loan.refresh_from_db()
        return loan

    def test_daily_charge_raises_every_installment(self):
        loan = self._disburse(self._product([RISK]))
        self.assertEqual(loan.total_repayment, Decimal("8550.00"))   # 7,650 + 30 × 30 days
        self.assertEqual(loan.disbursement_amount, Decimal("6000.00"))
        amounts = set(loan.repayment_schedule.values_list("amount_due", flat=True))
        self.assertEqual(amounts, {Decimal("285.00")})               # 255 + 30
        [fee] = loan.extra_fees
        self.assertEqual((fee["source"], fee["periods"], fee["amount"]), ("product", 30, "900.00"))

    def test_spread_even_when_processing_fee_has_own_row(self):
        loan = self._disburse(self._product([RISK], fee_placement="release_date"))
        amounts = set(loan.repayment_schedule.values_list("amount_due", flat=True))
        self.assertEqual(amounts, {Decimal("285.00")})

    def test_deducted_charge_comes_off_the_payout(self):
        loan = self._disburse(self._product([{**RISK, "frequency": "once", "value": "200", "recovery": "deduct"}]))
        self.assertEqual(loan.disbursement_amount, Decimal("5800.00"))
        self.assertEqual(loan.total_repayment, Decimal("7650.00"))

    def test_minimum_total_applies_to_short_terms(self):
        # KSh 30 a day but at least 900: a 14-day loan still pays 900, a 30-day one 900 too.
        product = self._product([{**RISK, "minimum": "900"}], repayment_cycle="daily", term_unit="days",
                                interest_rate_period="loan", min_term=14, max_term=30)
        short = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                               principal_amount=Decimal("6000"), term_override=14)
        short._calculate_loan_details()
        [fee] = short.extra_fees
        self.assertEqual((fee["periods"], fee["amount"]), (14, "900.00"))
        self.assertEqual(validate_product_charges([{**RISK, "minimum": ""}])[0].get("minimum"), None)
        with self.assertRaises(ValueError):
            validate_product_charges([{**RISK, "minimum": "-1"}])

    def test_loan_picks_another_allowed_cycle(self):
        product = self._product([], repayment_cycle="daily", term_unit="days", interest_rate_period="loan",
                                other_cycles=["weekly"])
        self.assertEqual(product.allowed_cycles(), ["daily", "weekly"])
        weekly = LoanApplication(loan_product=product, cycle_override="weekly").terms_product()
        self.assertEqual((weekly.repayment_cycle, weekly.installments), ("weekly", 4))
        self.assertEqual(product.per_loan_errors(cycle="monthly").keys(), {"cycle_override"})
        self.assertEqual(product.per_loan_errors(cycle="weekly"), {})
        loan = self._disburse_with(product, cycle_override="weekly")
        self.assertEqual(loan.repayment_schedule.filter(row_type="installment").count(), 4)

    def _disburse_with(self, product, **kw):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal("6000"), **kw)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat())
        loan.refresh_from_db()
        return loan

    def test_officer_cannot_resend_product_charge_as_own(self):
        from loans.services.extra_fees import validate_extra_fees
        self.assertEqual(validate_extra_fees([{"name": "Risk sharing fee", "value": "900", "source": "product"}]), [])

    def test_officer_lowers_a_product_charge_for_one_loan(self):
        from loans.services.extra_fees import validate_extra_fees
        sent = validate_extra_fees([{"name": "Risk sharing fee", "value": "10", "source": "product", "override": True}])
        loan = self._disburse_with(self._product([{**RISK, "minimum": "900"}]), extra_fees=sent)
        [fee] = loan.extra_fees
        self.assertEqual((fee["value"], fee["default_value"], fee["amount"]), ("10", "30", "300.00"))  # minimum dropped
        self.assertEqual(loan.total_repayment, Decimal("7950.00"))   # 7,650 + 10 × 30 days
        self.assertEqual(set(loan.repayment_schedule.values_list("amount_due", flat=True)), {Decimal("265.00")})

    def test_officer_waives_a_product_charge_for_one_client(self):
        from loans.services.extra_fees import validate_extra_fees
        sent = validate_extra_fees([{"name": "Risk sharing fee", "value": "0", "source": "product", "override": True}])
        product = self._product([RISK, {**RISK, "name": "Insurance", "frequency": "once", "value": "200"}])
        loan = self._disburse_with(product, extra_fees=sent)
        fees = {f["name"]: f["amount"] for f in loan.extra_fees}
        self.assertEqual(fees, {"Risk sharing fee": "0.00", "Insurance": "200.00"})
        self.assertEqual(loan.total_repayment, Decimal("7850.00"))   # 7,650 + 200 insurance only
        with self.assertRaises(ValueError):
            validate_extra_fees([{"name": "Risk sharing fee", "value": "-1", "source": "product", "override": True}])

    def test_validation(self):
        with self.assertRaises(ValueError):
            validate_product_charges([{**RISK, "frequency": "hourly"}])
        with self.assertRaises(ValueError):
            validate_product_charges([{**RISK, "value": "0"}])
