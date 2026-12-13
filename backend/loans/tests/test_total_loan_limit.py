# loans/tests/test_total_loan_limit.py
"""
With multiple active loans allowed, a member's loan limit caps everything they
owe across their loans, not each loan on its own.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError

from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService


class TotalLoanLimitTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Limit", last_name="Admin", phone_number="+254700000390",
            email="limit.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Limit", last_name="Borrower", phone_number="+254700000391"),
            is_activated=True, credit_score=90, loan_limit=Decimal("20000"),
        )
        self.product = LoanProduct.objects.create(
            name="L", interest_rate=Decimal("10.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("1000000"), min_amount=Decimal("100"),
            minimum_credit_score=0,
        )

    def _apply(self, amount):
        return LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal(amount))

    def _disburse(self, loan):
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date.today().isoformat())
        loan.refresh_from_db()
        return loan

    def test_second_loan_must_fit_in_what_is_left(self):
        self._apply("12000")
        self._apply("8000")  # exactly fills the limit
        with self.assertRaises(ValidationError) as ctx:
            self._apply("100")
        self.assertIn("most they can borrow now is 0", str(ctx.exception))

    def test_interest_does_not_use_up_the_limit(self):
        # 20,000 principal owes 22,000 with interest, but only the principal counts.
        self._disburse(self._apply("15000"))
        self._apply("5000")

    def test_repaying_frees_room(self):
        from loans.services.manual_repayment_service import record_manual_repayment
        loan = self._disburse(self._apply("20000"))
        with self.assertRaises(ValidationError):
            self._apply("5000")
        record_manual_repayment(loan=loan, amount=Decimal("11000"), payment_date=date.today(),
                                payment_method="cash", reference="PAY1")
        loan.refresh_from_db()
        room = self.member.loan_limit - min(loan.outstanding_balance, loan.principal_amount)
        self._apply(str(room))

    def test_closed_and_rejected_loans_do_not_count(self):
        old = self._apply("20000")
        LoanApplication.objects.filter(pk=old.pk).update(loan_status=LoanApplication.LoanStatus.REJECTED)
        self._apply("20000")

    def test_single_loan_mode_unchanged(self):
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.filter(id=1).update(allow_multiple_active_loans=False)
        self._apply("5000")
        with self.assertRaises(ValidationError) as ctx:
            self._apply("5000")
        self.assertIn("already has an active or pending loan", str(ctx.exception))
