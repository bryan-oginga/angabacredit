# loans/tests/test_undo_disbursement.py
"""
Undoing a payout recorded by mistake (loans.services.disbursement_correction.undo)
and recording failed automatic postings again (accounting_service.retry_failed_postings).
"""
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError

from finance.models.accounting import JournalEntry, LedgerSettings, PostingFailure
from finance.models.general_ledger import GeneralLedger
from finance.services import accounting_service as acc
from loans.models.loan_application import LoanApplication
from loans.services import disbursement_correction
from loans.tests.test_accounting import _LoanFixture, _balance


class UndoDisbursementTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def test_undo_puts_the_loan_back_to_approved_and_clears_the_books(self):
        loan = self._disbursed_loan("10000")
        self.assertEqual(_balance("1210"), Decimal("10000.00"))

        disbursement_correction.undo(loan, reason="Wrong client", undone_by="Acc Admin")
        loan.refresh_from_db()
        self.member.refresh_from_db()

        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.APPROVED)
        self.assertIsNone(loan.disbursement_date)
        self.assertFalse(loan.repayment_schedule.exists())
        self.assertFalse(GeneralLedger.objects.filter(loan_application=loan).exists())
        self.assertEqual(self.member.account_balance, Decimal("0.00"))
        self.assertEqual(_balance("1210"), Decimal("0.00"))
        self.assertTrue(loan.audit_logs.filter(description__startswith="Disbursement undone").exists())
        self._assert_balanced()

    def test_reason_is_required(self):
        loan = self._disbursed_loan("10000")
        with self.assertRaises(ValidationError):
            disbursement_correction.undo(loan, reason=" ")

    def test_refused_once_a_payment_is_recorded(self):
        loan = self._disbursed_loan("10000")
        self._repay(loan, "3000")
        with self.assertRaises(ValidationError) as ctx:
            disbursement_correction.undo(loan, reason="Wrong client")
        self.assertIn("payments", " ".join(ctx.exception.messages))
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_later_loans_keep_a_consistent_running_balance(self):
        from settings.models.governance_settings import GovernanceSettings
        gov, _ = GovernanceSettings.objects.get_or_create(id=1)
        gov.allow_multiple_active_loans = True
        gov.save()
        first = self._disbursed_loan("10000")
        second = self._disbursed_loan("5000")
        disbursement_correction.undo(first, reason="Recorded twice")
        later = GeneralLedger.objects.get(loan_application=second)
        self.assertEqual(later.balance_before, Decimal("0.00"))
        self.assertEqual(later.balance_after, Decimal("-5000.00"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.account_balance, Decimal("-5000.00"))

    def test_undone_loan_can_be_disbursed_again(self):
        from loans.services.disbursement_service import LoanDisbursementService
        loan = self._disbursed_loan("10000")
        disbursement_correction.undo(loan, reason="Wrong date and method")
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertEqual(_balance("1210"), Decimal("10000.00"))
        self._assert_balanced()


class RetryFailedPostingsTests(_LoanFixture):

    def test_a_failed_payout_posting_is_recorded_on_retry(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        with mock.patch.object(acc, "post_disbursement", side_effect=RuntimeError("boom")):
            loan = self._disbursed_loan("10000")
        self.assertEqual(PostingFailure.objects.filter(resolved_at__isnull=True).count(), 1)
        self.assertFalse(JournalEntry.objects.filter(source_type="disbursement").exists())

        posted, failing = acc.retry_failed_postings()
        self.assertEqual((posted, failing), (1, []))
        self.assertEqual(_balance("1210"), Decimal("10000.00"))
        self.assertFalse(PostingFailure.objects.filter(resolved_at__isnull=True).exists())
        self.assertTrue(loan.pk)
