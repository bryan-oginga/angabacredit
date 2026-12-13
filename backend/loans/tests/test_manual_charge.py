# loans/tests/test_manual_charge.py
"""
Adding a penalty or fee by hand: the balance grows, the charge is audited,
only running loans can be charged, and once paid the money lands in Penalty
Income and Fee Income as separate accounts.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError

from insights.tests import _MigratedTenantTestCase
from loans.models import LoanAuditLog
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import manual_charge
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService


class ManualChargeTests(_MigratedTenantTestCase):

    def setUp(self):
        from finance.models.accounting import LedgerSettings
        from finance.services import accounting_service as acc
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        acc.seed_chart_of_accounts()
        LedgerSettings.objects.update_or_create(pk=1, defaults={"enabled": True})
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Charge", last_name="Admin", phone_number="+254700000290",
            email="charge.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Charge", last_name="Borrower", phone_number="+254700000291"),
            is_activated=True, credit_score=90, loan_limit=Decimal("1000000"),
        )
        self.product = LoanProduct.objects.create(
            name="C", interest_rate=Decimal("10.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("1000000"), min_amount=Decimal("100"),
            minimum_credit_score=0,
        )
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal("10000"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date.today().isoformat())
        loan.refresh_from_db()
        self.loan = loan

    def test_penalty_and_fee_raise_the_balance_and_are_audited(self):
        before = self.loan.outstanding_balance
        manual_charge.charge(self.loan, kind="penalty", amount="500", reason="Late visit", charged_by="Admin")
        manual_charge.charge(self.loan, kind="fee", amount="300", reason="Logbook search", charged_by="Admin")
        loan = LoanApplication.objects.get(pk=self.loan.pk)
        self.assertEqual(loan.outstanding_balance, before + Decimal("800"))
        self.assertEqual(loan.loan_penalty, Decimal("500"))
        self.assertTrue(LoanAuditLog.objects.filter(loan=loan, event_type=LoanAuditLog.EventType.FEE_CHARGED).exists())
        self.assertTrue(LoanAuditLog.objects.filter(loan=loan, event_type=LoanAuditLog.EventType.PENALTY_APPLIED,
                                                    metadata__manual=True).exists())

    def test_needs_reason_and_running_loan(self):
        with self.assertRaises(ValidationError):
            manual_charge.charge(self.loan, kind="fee", amount="300", reason="")
        pending = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                                 principal_amount=Decimal("1000"))
        with self.assertRaises(ValidationError):
            manual_charge.charge(pending, kind="penalty", amount="100", reason="x")

    def test_paid_charges_book_to_penalty_and_fee_income(self):
        from finance.models.accounting import JournalLine
        from finance.services import accounting_service as acc
        from loans.services.manual_repayment_service import record_manual_repayment

        manual_charge.charge(self.loan, kind="penalty", amount="500", reason="Late")
        manual_charge.charge(self.loan, kind="fee", amount="300", reason="Search")
        loan = LoanApplication.objects.get(pk=self.loan.pk)
        record_manual_repayment(loan=loan, amount=loan.outstanding_balance, payment_date=date.today(),
                                payment_method="cash", reference="PAYALL")

        def income(code):
            lines = JournalLine.objects.filter(account__code=code, entry__is_reversed=False)
            return sum((l.credit - l.debit for l in lines), Decimal("0"))
        self.assertEqual(income(acc.PENALTY), Decimal("500.00"))
        self.assertEqual(income(acc.FEE), Decimal("300.00"))
