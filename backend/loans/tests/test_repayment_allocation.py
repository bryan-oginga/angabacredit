# loans/tests/test_repayment_allocation.py
"""
Clients with several open loans: which loan a payment goes to (loan ref, or
the organisation's repayment order), spill-over of what's left once a loan is
paid off, and moving a repayment between a client's loans in Reconciliation.
"""
import json
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from finance.models.accounting import LedgerSettings
from finance.models.general_ledger import GeneralLedger
from finance.models.reconciliation import ReconciliationAction
from finance.services import accounting_service as acc
from finance.services import reconciliation_service as recon
from integrations.views.c2b_callback import MpesaConfirmationView
from loans.models.loan_application import LoanApplication
from loans.services.repayment_allocation import open_loan_for_payment, ordered_open_loans
from loans.tests.test_reconciliation import _ReconFixture
from settings.models.governance_settings import GovernanceSettings
from settings.utils import tenant_localdate

Kind = ReconciliationAction.Kind
Order = GovernanceSettings.RepaymentOrder
D = Decimal


class _TwoLoans(_ReconFixture):
    books = False

    def setUp(self):
        super().setUp()
        if self.books:
            LedgerSettings.objects.create(pk=1, enabled=True)
            acc.seed_chart_of_accounts()
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        self.member.id_number = "11112222"
        self.member.save(update_fields=["id_number"])
        recon.wallet_for(self.member)
        self.older = self._disbursed_loan("10000")      # repays 12,000 (4 × 3,000)
        self.newer = self._disbursed_loan("20000")      # repays 24,000 (4 × 6,000)

    def _gov(self, **fields):
        GovernanceSettings.objects.filter(id=1).update(**fields)

    def _pay_bill(self, amount, bill_ref):
        """The paybill callback's routing + repayment, without the HTTP/tenant plumbing."""
        view = MpesaConfirmationView()
        loan, _ = open_loan_for_payment(bill_ref)
        c2b = self._c2b(amount, bill_ref=bill_ref)
        view._process_loan_repayment(loan=loan, c2b_tx=c2b)
        for l in (self.older, self.newer):
            l.refresh_from_db()
        return loan, c2b


class RoutingTests(_TwoLoans):

    def test_id_payment_follows_the_organisation_order(self):
        self.assertEqual(ordered_open_loans(self.member).first(), self.newer)         # default: newest
        self._gov(repayment_allocation_order=Order.OLDEST)
        self.assertEqual(ordered_open_loans(self.member).first(), self.older)

        self._gov(repayment_allocation_order=Order.MOST_OVERDUE)
        first = self.newer.repayment_schedule.order_by("due_date").first()
        first.due_date = tenant_localdate() - timedelta(days=3)
        first.save(update_fields=["due_date"])
        self.assertEqual(ordered_open_loans(self.member).first(), self.newer)

        loan, _ = self._pay_bill("3000", "11112222")
        self.assertEqual(loan, self.newer)
        self.assertEqual(self._paid(self.newer), D("3000"))

    def test_loan_ref_as_account_number_targets_that_loan(self):
        loan, _ = self._pay_bill("3000", self.older.application_ref.lower())
        self.assertEqual(loan, self.older)
        self.assertEqual(self._paid(self.older), D("3000"))
        self.assertEqual(self._paid(self.newer), D("0"))


class SpillOverTests(_TwoLoans):

    def test_off_by_default_rest_goes_to_wallet(self):
        self._gov(repayment_allocation_order=Order.OLDEST)
        _, c2b = self._pay_bill("20000", "11112222")
        self.assertEqual(self.older.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(self._paid(self.newer), D("0"))
        self.assertEqual(self._wallet(self.member), D("8000"))
        self.assertEqual(GeneralLedger.objects.get(mpesa_receipt=c2b.trans_id).amount, D("20000"))

    def test_spills_to_next_loan(self):
        self._gov(repayment_allocation_order=Order.OLDEST, spill_over_repayments=True)
        _, c2b = self._pay_bill("20000", "11112222")
        self.assertEqual(self.older.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(self._paid(self.newer), D("8000"))
        self.assertEqual(self._wallet(self.member), D("0"))
        first = GeneralLedger.objects.get(mpesa_receipt=c2b.trans_id)
        second = GeneralLedger.objects.get(mpesa_receipt=f"{c2b.trans_id}-2")
        self.assertEqual((first.loan_application, first.amount), (self.older, D("12000")))
        self.assertEqual((second.loan_application, second.amount), (self.newer, D("8000")))

    def test_what_is_left_after_every_loan_goes_to_wallet(self):
        self._gov(repayment_allocation_order=Order.OLDEST, spill_over_repayments=True)
        self._pay_bill("40000", "11112222")
        self.assertEqual(self.newer.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(self._wallet(self.member), D("4000"))

    def test_manual_repayment_spills_too(self):
        self._gov(spill_over_repayments=True)                       # newest first for the spill
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        response = Client().post(
            f"/api/v1/loans/loan-applications/{self.older.pk}/repay/",
            data=json.dumps({"amount": "15000", "payment_date": str(tenant_localdate()), "payment_method": "cash"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self._paid(self.older), D("12000"))
        self.assertEqual(self._paid(self.newer), D("3000"))


class MoveRepaymentTests(_TwoLoans):
    books = True

    def test_move_part_of_a_repayment(self):
        entry = self._repay(self.older, "6000")
        action = self._act(Kind.MOVE_REPAYMENT, amount=D("2000"), ledger_entry=entry, to_loan=self.newer)
        self.assertEqual(action.status, ReconciliationAction.Status.DONE)
        self.assertEqual(self._paid(self.older), D("4000"))
        self.assertEqual(self._paid(self.newer), D("2000"))
        self._assert_balanced()
        self.assertEqual(_suspense_balance(), D("0"))

    def test_move_whole_repayment_reopens_nothing_it_should_not(self):
        entry = self._repay(self.older, "12000")                   # pays the older loan off
        self.older.refresh_from_db()
        self.assertEqual(self.older.loan_status, LoanApplication.LoanStatus.CLOSED)
        self._act(Kind.MOVE_REPAYMENT, amount=D("12000"), ledger_entry=entry, to_loan=self.newer)
        self.older.refresh_from_db()
        self.assertEqual(self.older.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertEqual(self._paid(self.older), D("0"))
        self.assertEqual(self._paid(self.newer), D("12000"))
        self._assert_balanced()

    def test_move_rules(self):
        entry = self._repay(self.older, "3000")
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.MOVE_REPAYMENT, amount=D("3500"), ledger_entry=entry, to_loan=self.newer)
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.MOVE_REPAYMENT, amount=D("1000"), ledger_entry=entry, to_loan=self.older)
        other_loan = LoanApplication.objects.create(
            applicant=self.other, loan_product=self.product, principal_amount=D("5000"))
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.MOVE_REPAYMENT, amount=D("1000"), ledger_entry=entry, to_loan=other_loan)


def _suspense_balance():
    return acc._account_balance(acc.SUSPENSE)
