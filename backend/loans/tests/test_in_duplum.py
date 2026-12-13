# loans/tests/test_in_duplum.py
"""
The in duplum cap (loans.services.in_duplum), per product:
statutory = after a loan is non-performing, new charges stop at the principal
owed then; strict = all charges over the loan's life stop at the principal;
off = no cap.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError

from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import in_duplum
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from loans.services.manual_charge import charge
from settings.utils import tenant_localdate


class InDuplumTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from settings.models.financial_settings import FinancialSettings
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Cap", last_name="Admin", phone_number="+254700000390",
            email="cap.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Cap", last_name="Borrower", phone_number="+254700000391",
            ),
            credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        FinancialSettings.objects.update_or_create(id=1, defaults={"processing_fee_enabled": False,
                                                                   "loan_processing_fee": Decimal("0")})
        self.today = tenant_localdate()

    def _product(self, mode):
        return LoanProduct.objects.create(
            name=f"Cap {mode}", interest_rate=Decimal("27.00"), loan_duration=30, installment_frequency=30,
            installments=1, loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("100"), minimum_credit_score=0, legal_fee_rate=Decimal("0"),
            processing_fee=Decimal("0"), disbursement_type=LoanProduct.DisbursementType.FULL, in_duplum=mode,
        )

    def _loan(self, mode, days_ago):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self._product(mode),
                                              principal_amount=Decimal("10000"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=(self.today - timedelta(days=days_ago)).isoformat())
        loan.refresh_from_db()
        return loan

    def _penalty(self, loan, amount, source="added by staff"):
        return charge(loan, kind="penalty", amount=amount, reason="Late", charged_by="test", source=source)

    def test_strict_caps_all_charges_at_the_principal(self):
        loan = self._loan("strict", days_ago=5)
        # 10,000 lent, 2,700 interest already: 7,300 left.
        self.assertEqual(in_duplum.room(loan, self.today), Decimal("7300.00"))
        row = self._penalty(loan, "9000")
        self.assertEqual(row.penalty_amount, Decimal("7300.00"))
        self.assertIn("in duplum", row.description)
        with self.assertRaisesMessage(ValidationError, "in duplum cap"):
            self._penalty(loan, "1")
        # A system charge with no room is skipped, not an error.
        self.assertIsNone(self._penalty(loan, "100", source="at maturity"))

    def test_statutory_caps_only_after_the_loan_is_non_performing(self):
        performing = self._loan("statutory", days_ago=40)       # 10 days in arrears
        self.assertIsNone(in_duplum.room(performing, self.today))
        self.assertEqual(self._penalty(performing, "15000").penalty_amount, Decimal("15000.00"))

        bad = self._loan("statutory", days_ago=200)             # 170 days in arrears
        self.assertEqual(in_duplum.room(bad, self.today), Decimal("10000.00"))
        bad.refresh_from_db()
        self.assertEqual(bad.in_duplum_principal, Decimal("10000.00"))
        self.assertEqual(bad.in_duplum_npl_on, self.today - timedelta(days=200 - 30 - 91))
        self.assertEqual(self._penalty(bad, "12000").penalty_amount, Decimal("10000.00"))
        with self.assertRaises(ValidationError):
            self._penalty(bad, "1")
        s = in_duplum.status(bad, self.today)
        self.assertEqual((s["active"], s["room"]), (True, "0.00"))

    def test_off_never_caps(self):
        loan = self._loan("off", days_ago=200)
        self.assertIsNone(in_duplum.room(loan, self.today))
        self.assertEqual(self._penalty(loan, "50000").penalty_amount, Decimal("50000.00"))
