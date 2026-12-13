# loans/tests/test_flexible_terms.py
"""
Flexible loan terms end-to-end: product → approval totals → disbursement
schedule → books. Products left on the original rules must produce exactly
the schedules the original code did.
"""
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from finance.models.accounting import LedgerSettings
from finance.services import accounting_service as acc
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import interest_calculator
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from settings.models.financial_settings import FinancialSettings


class FlexibleTermsTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Terms", last_name="Admin", phone_number="+254700000080",
            email="terms.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Terms", last_name="Borrower", phone_number="+254700000081",
            ),
            credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})

    def _product(self, **kw):
        defaults = dict(
            name="P", interest_rate=Decimal("20.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("10000000"), min_amount=Decimal("100"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"), processing_fee=Decimal("0.00"),
        )
        defaults.update(kw)
        return LoanProduct.objects.create(**defaults)

    def _disburse(self, product, principal, on=date(2026, 1, 31)):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal(principal))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin, disbursement_date=on.isoformat())
        loan.refresh_from_db()
        return loan, list(loan.repayment_schedule.order_by("installment_number"))

    # ── Original rules unchanged ──────────────────────────────────────────────

    def test_original_flat_product_unchanged(self):
        loan, rows = self._disburse(self._product(), "10000")
        self.assertEqual(loan.loan_yield, Decimal("2000.00"))                    # P × 20%
        self.assertEqual([r.amount_due for r in rows], [Decimal("3000.00")] * 4)
        self.assertEqual([r.due_date for r in rows], [date(2026, 2, 7), date(2026, 2, 14), date(2026, 2, 21), date(2026, 2, 28)])
        self.assertEqual(loan.due_date, date(2026, 2, 28))
        self.assertIsNone(rows[0].principal_due)                                  # books off → columns untouched

    def test_original_reducing_product_unchanged(self):
        FinancialSettings.objects.update_or_create(
            id=FinancialSettings.objects.first().id if FinancialSettings.objects.exists() else None,
            defaults={"interest_calculation_method": FinancialSettings.InterestCalculationMethod.REDUCING_BALANCE},
        )
        loan, rows = self._disburse(self._product(), "10000")
        expected_yield = interest_calculator.reducing_balance_yield(Decimal("10000"), Decimal("20"), 4)
        self.assertEqual(loan.loan_yield, expected_yield)
        parts = interest_calculator.reducing_balance_installments(Decimal("10000"), Decimal("20"), 4)
        expected = [(p + i).quantize(Decimal("0.01")) for p, i in parts[:-1]]
        self.assertEqual([r.amount_due for r in rows[:-1]], expected)
        self.assertEqual(sum(r.amount_due for r in rows), loan.total_repayment)

    # ── Flexible terms ────────────────────────────────────────────────────────

    def test_monthly_annuity_product(self):
        product = self._product(
            interest_rate=Decimal("2.00"), interest_rate_period="month", interest_method="reducing_equal_installment",
            repayment_cycle="monthly", term_unit="months", loan_duration=12,
        )
        self.assertEqual(product.installments, 12)
        self.assertEqual(product.loan_type, LoanProduct.LoanType.INSTALLMENT)
        loan, rows = self._disburse(product, "100000")
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0].amount_due, Decimal("9455.96"))
        self.assertTrue(all(abs(r.amount_due - Decimal("9455.96")) <= Decimal("0.05") for r in rows))
        self.assertEqual(rows[0].due_date, date(2026, 2, 28))                     # 31 Jan + 1 month, clamped
        self.assertEqual(rows[-1].due_date, date(2027, 1, 31))
        self.assertEqual(loan.due_date, rows[-1].due_date)                        # maturity = last installment
        self.assertEqual(loan.loan_yield, sum(r.amount_due for r in rows) - Decimal("100000"))
        self.assertEqual(loan.total_repayment, sum(r.amount_due for r in rows))

    def test_daily_product(self):
        product = self._product(
            interest_rate=Decimal("10.00"), interest_rate_period="month", interest_method="flat",
            repayment_cycle="daily", term_unit="days", loan_duration=30,
        )
        loan, rows = self._disburse(product, "3000", on=date(2026, 3, 1))
        self.assertEqual(len(rows), 30)
        self.assertEqual(loan.loan_yield, Decimal("300.00"))
        self.assertEqual(rows[0].due_date, date(2026, 3, 2))
        self.assertEqual(loan.due_date, date(2026, 3, 31))

    def test_lump_sum_per_month_rate(self):
        product = self._product(
            interest_rate=Decimal("10.00"), interest_rate_period="month", interest_method="flat",
            repayment_cycle="lump_sum", term_unit="months", loan_duration=3,
        )
        self.assertEqual(product.loan_type, LoanProduct.LoanType.BULLET)
        loan, rows = self._disburse(product, "10000", on=date(2026, 1, 15))
        self.assertEqual(len(rows), 1)
        self.assertEqual(loan.loan_yield, Decimal("3000.00"))
        self.assertEqual(rows[0].due_date, date(2026, 4, 15))

    def test_books_get_exact_split_for_annuity(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        product = self._product(
            interest_rate=Decimal("2.00"), interest_rate_period="month", interest_method="reducing_equal_installment",
            repayment_cycle="monthly", term_unit="months", loan_duration=12,
        )
        loan, rows = self._disburse(product, "100000")
        self.assertEqual(rows[0].interest_due, Decimal("2000.00"))                # 2% of 100,000
        self.assertEqual(rows[-1].interest_due < rows[0].interest_due, True)
        self.assertEqual(sum(r.principal_due for r in rows), Decimal("100000.00"))

    def test_term_shorter_than_cycle_is_rejected(self):
        from loans.api.serializers.loan_product_serializer import AddLoanProductSerializer
        s = AddLoanProductSerializer(data={
            "name": "Bad", "interest_rate": "5", "loan_duration": 10, "term_unit": "days", "repayment_cycle": "monthly",
            "max_amount": "1000", "min_amount": "100", "minimum_credit_score": 0,
        })
        self.assertFalse(s.is_valid())
        self.assertIn("loan_duration", s.errors)

    # ── Product form support ──────────────────────────────────────────────────

    def _preview(self, **data):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from loans.api.views.loan_calculator import ProductSchedulePreviewView
        request = APIRequestFactory().post("/x/", data, format="json")
        force_authenticate(request, user=self.admin.user)
        return ProductSchedulePreviewView.as_view()(request)

    def test_preview_unsaved_product(self):
        res = self._preview(interest_rate="2", principal="100000", repayment_cycle="monthly", term_unit="months",
                            loan_duration=12, interest_method="reducing_equal_installment", interest_rate_period="month")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["installments"], 12)
        self.assertEqual(res.data["rows"][0]["amount"], "9455.96")
        bad = self._preview(interest_rate="2", repayment_cycle="monthly", term_unit="days", loan_duration=10)
        self.assertEqual(bad.status_code, 400)

    def test_per_period_rate_needs_flexible_terms(self):
        from loans.api.serializers.loan_product_serializer import AddLoanProductSerializer
        s = AddLoanProductSerializer(data={
            "name": "X", "interest_rate": "5", "loan_duration": 28, "installment_frequency": 7,
            "interest_rate_period": "month", "max_amount": "1000", "min_amount": "100", "minimum_credit_score": 0,
        })
        self.assertFalse(s.is_valid())
        self.assertIn("interest_rate_period", s.errors)

    def test_original_rules_product_with_newer_method_is_consistent(self):
        product = self._product(interest_method="reducing_equal_installment")   # no repayment_cycle
        loan, rows = self._disburse(product, "10000")
        self.assertEqual(loan.total_repayment, sum(r.amount_due for r in rows))
        self.assertEqual(loan.loan_yield, sum(r.amount_due for r in rows) - Decimal("10000"))

    # ── Per-loan terms (5c) ───────────────────────────────────────────────────

    def _annuity_product(self, **kw):
        return self._product(
            interest_rate=Decimal("2.00"), interest_rate_period="month", interest_method="reducing_equal_installment",
            repayment_cycle="monthly", term_unit="months", loan_duration=12,
            min_term=6, max_term=24, min_interest_rate=Decimal("1.50"), max_interest_rate=Decimal("3.00"), **kw,
        )

    def test_loan_with_its_own_term(self):
        product = self._annuity_product()
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal("60000"), term_override=6)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin, disbursement_date="2026-01-15")
        loan.refresh_from_db()
        rows = list(loan.repayment_schedule.order_by("installment_number"))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1].due_date, date(2026, 7, 15))
        self.assertEqual(loan.due_date, date(2026, 7, 15))
        self.assertEqual(loan.term_label, "6 months")
        self.assertEqual(loan.total_repayment, sum(r.amount_due for r in rows))

    def _weekly_product(self, **kw):
        """Basiima's shape: 24 weeks, weekly, monthly allowed per loan."""
        return self._product(
            interest_rate=Decimal("1.20"), interest_rate_period="week", interest_method="flat",
            repayment_cycle="weekly", term_unit="weeks", loan_duration=24, other_cycles=["monthly"], **kw,
        )

    def test_term_in_another_unit(self):
        product = self._weekly_product()
        # 4 weeks on a monthly cycle is shorter than one cycle; 4 months is not.
        self.assertIn("term_override", product.per_loan_errors(term=4, cycle="monthly"))
        self.assertEqual(product.per_loan_errors(term=4, cycle="monthly", unit="months"), {})
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                              principal_amount=Decimal("100000"), term_override=4,
                                              cycle_override="monthly", term_unit_override="months")
        self.assertEqual(loan.terms_product().installments, 4)
        self.assertEqual(loan.term_label, "4 months")
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin, disbursement_date="2026-01-15")
        loan.refresh_from_db()
        rows = list(loan.repayment_schedule.exclude(row_type="penalty").order_by("installment_number"))
        self.assertEqual([r.due_date for r in rows][-1], date(2026, 5, 15))
        self.assertEqual(len(rows), 4)

    def test_term_unit_limits_and_standard_products(self):
        product = self._weekly_product(min_term=4, max_term=52)
        self.assertEqual(product.per_loan_errors(term=6, unit="months"), {})        # ~26 weeks
        self.assertIn("term_override", product.per_loan_errors(term=2, unit="years"))   # ~104 weeks
        self.assertIn("term_override", product.per_loan_errors(term=6, unit="fortnights"))
        standard = self._product()
        self.assertEqual(standard.per_loan_errors(term=28, unit="days"), {})
        self.assertIn("term_override", standard.per_loan_errors(term=2, unit="months"))

    def test_per_loan_limits(self):
        product = self._annuity_product()
        self.assertEqual(product.per_loan_errors(rate=Decimal("2.5"), term=12), {})
        self.assertIn("interest_rate", product.per_loan_errors(rate=Decimal("3.5")))
        self.assertIn("term_override", product.per_loan_errors(term=30))
        self.assertIn("term_override", self._product().per_loan_errors(term=6))   # standard terms: no override

        from rest_framework.test import APIRequestFactory, force_authenticate
        from loans.api.views.loan_calculator import LoanCalculationPreviewView
        request = APIRequestFactory().post("/x/", {"loan_product": product.pk, "principal_amount": "60000",
                                                   "term_override": 36}, format="json")
        force_authenticate(request, user=self.admin.user)
        res = LoanCalculationPreviewView.as_view()(request)
        self.assertEqual(res.status_code, 400)
        self.assertIn("term_override", res.data)

        request = APIRequestFactory().post("/x/", {"loan_product": product.pk, "principal_amount": "60000",
                                                   "term_override": 6}, format="json")
        force_authenticate(request, user=self.admin.user)
        res = LoanCalculationPreviewView.as_view()(request)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(res.data["installments"]), 6)
        self.assertEqual(res.data["term"], "6 months")
