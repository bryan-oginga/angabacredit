# loans/tests/test_penalty_waiver.py
"""
Waiving penalties: only the unpaid part of a penalty is waived, the loan's
balance and penalty total follow, every waiver is audited with its reason,
and "stop future penalties" sets the loan's penalty_waived flag.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError

from insights.tests import _MigratedTenantTestCase
from loans.models import LoanAuditLog, LoanRepaymentSchedule
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import penalty_waiver
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService


class PenaltyWaiverTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Waive", last_name="Admin", phone_number="+254700000190",
            email="waive.admin@example.com", password="TestPass123!",
        )
        member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Waive", last_name="Borrower", phone_number="+254700000191",
            ),
            is_activated=True, credit_score=90, loan_limit=Decimal("10000000.00"),
        )
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        product = LoanProduct.objects.create(
            name="W", interest_rate=Decimal("20.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("10000000"), min_amount=Decimal("100"),
            minimum_credit_score=0,
        )
        loan = LoanApplication.objects.create(applicant=member, loan_product=product, principal_amount=Decimal("10000"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat())
        loan.refresh_from_db()
        self.loan = loan
        # Two penalties: 5% on the first installment (half of it paid), and a rule-style penalty row.
        first = loan.repayment_schedule.order_by("installment_number").first()
        first.penalty_amount = Decimal("150.00")
        first.amount_paid = Decimal("100.00")
        first.save()
        self.first = first
        self.extra = LoanRepaymentSchedule.objects.create(
            loan=loan, installment_number=99, due_date=date(2026, 3, 1), amount_due=Decimal("0"),
            penalty_amount=Decimal("500.00"), row_type=LoanRepaymentSchedule.RowType.PENALTY,
            description="Late fee", penalty_key="test:1",
        )
        loan.loan_penalty = Decimal("650.00")
        loan.save(update_fields=["loan_penalty"])
        loan.recalculate_outstanding_balance()

    def test_lists_paid_and_unpaid_parts(self):
        rows = {r["id"]: r for r in penalty_waiver.penalties(self.loan)}
        self.assertEqual(rows[self.first.pk]["paid"], Decimal("100.00"))
        self.assertEqual(rows[self.first.pk]["unpaid"], Decimal("50.00"))
        self.assertEqual(rows[self.extra.pk]["unpaid"], Decimal("500.00"))

    def test_waive_one_row(self):
        before = LoanApplication.objects.get(pk=self.loan.pk).outstanding_balance
        waived = penalty_waiver.waive(self.loan, row_ids=[self.extra.pk], reason="Agreed on call", waived_by="Admin")
        self.assertEqual(waived, Decimal("500.00"))
        self.extra.refresh_from_db()
        self.assertEqual(self.extra.penalty_amount, Decimal("0.00"))
        self.assertTrue(self.extra.is_paid)
        self.assertEqual(self.extra.penalty_key, "test:1")       # never re-charged
        loan = LoanApplication.objects.get(pk=self.loan.pk)
        self.assertEqual(loan.outstanding_balance, before - Decimal("500.00"))
        self.assertEqual(loan.loan_penalty, Decimal("150.00"))
        log = LoanAuditLog.objects.filter(loan=loan, event_type=LoanAuditLog.EventType.PENALTY_WAIVED).get()
        self.assertIn("Agreed on call", log.description)

    def test_waive_all_keeps_paid_part_and_can_stop_future(self):
        waived = penalty_waiver.waive(self.loan, reason="Hardship", waived_by="Admin", stop_future=True)
        self.assertEqual(waived, Decimal("550.00"))
        self.first.refresh_from_db()
        self.assertEqual(self.first.penalty_amount, Decimal("100.00"))   # the paid 100 stays
        self.assertTrue(LoanApplication.objects.get(pk=self.loan.pk).penalty_waived)

    def test_needs_a_reason_and_something_to_waive(self):
        with self.assertRaises(ValidationError):
            penalty_waiver.waive(self.loan, reason=" ", waived_by="Admin")
        penalty_waiver.waive(self.loan, reason="All", waived_by="Admin")
        with self.assertRaises(ValidationError):
            penalty_waiver.waive(self.loan, reason="Again", waived_by="Admin")
