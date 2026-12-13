# loans/tests/test_stk_c2b_link.py
"""
An STK repayment to a paybill can arrive as the STK callback, the STK-query
fallback (provisional "QRY-…" receipt) and the paybill's C2B confirmation —
in any order. The loan must be credited exactly once, and a payment that
can't be credited must sit on Unmatched payments and nowhere else.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.utils import timezone

from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger
from finance.models.mpesa_stk_transaction import MpesaSTKTransaction as STK
from finance.models.reconciliation import ReconciliationAction, SuspenseItem
from finance.services import reconciliation_service as recon
from integrations.services.stk_c2b_link import PAID_BY_C2B, PAID_BY_C2B_UNMATCHED
from integrations.views.c2b_callback import MpesaConfirmationView
from loans.tests.test_reconciliation import _ReconFixture
from ussd.tasks.process_stk_repayment import process_stk_repayment_task

D = Decimal
S = STK.TransactionStatus


class StkC2bTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        self.loan = self._disbursed_loan("10000")      # 4 × 3,000
        self._pushes = 0

    # ── helpers ────────────────────────────────────────────────────────────

    def _push(self, amount="3000", minutes_ago=0):
        self._pushes += 1
        stk = STK.objects.create(
            loan_application=self.loan, member=self.member, phone_number="254700000091",
            amount=D(amount), checkout_request_id=f"ws_CO_{self._pushes:04d}", status=S.PROCESSING,
        )
        if minutes_ago:
            STK.objects.filter(pk=stk.pk).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))
            stk.refresh_from_db()
        return stk

    def _callback(self, stk, receipt):
        return process_stk_repayment_task(
            checkout_request_id=stk.checkout_request_id,
            callback_data={"ResultCode": 0, "ResultDesc": "ok", "CallbackMetadata": {"Item": [
                {"Name": "MpesaReceiptNumber", "Value": receipt},
                {"Name": "Amount", "Value": float(stk.amount)},
            ]}},
            schema_name=connection.schema_name,
        )

    def _query_credit(self, stk):
        return self._callback(stk, f"QRY-{stk.checkout_request_id}")

    def _echo(self, amount="3000"):
        """The paybill's C2B confirmation of an STK push (account = loan ref)."""
        return self._c2b(amount, bill_ref=self.loan.application_ref)

    def _route(self, c2b):
        MpesaConfirmationView()._route(c2b)

    def _credited(self):
        return self._paid(self.loan)

    def _reload(self, stk):
        stk.refresh_from_db()
        return stk

    # ── orderings ──────────────────────────────────────────────────────────

    def test_callback_then_c2b(self):
        stk, c2b = self._push(), self._echo()
        self._callback(stk, c2b.trans_id)
        self._route(c2b)
        self.assertEqual(self._credited(), D("3000"))
        self.assertFalse(SuspenseItem.objects.filter(c2b_transaction=c2b).exists())

    def test_query_credit_then_c2b_then_late_callback(self):
        stk, c2b = self._push(), self._echo()
        self._query_credit(stk)
        self.assertEqual(self._credited(), D("3000"))

        self._route(c2b)
        self.assertEqual(self._credited(), D("3000"))
        self.assertEqual(self._reload(stk).mpesa_receipt, c2b.trans_id)
        self.assertFalse(GeneralLedger.objects.filter(mpesa_receipt__startswith="QRY-").exists())
        self.assertTrue(GeneralLedger.objects.filter(mpesa_receipt=c2b.trans_id).exists())

        self._callback(stk, c2b.trans_id)
        self.assertEqual(self._credited(), D("3000"))
        self.assertFalse(SuspenseItem.objects.exists())

    def test_c2b_first_then_callback_and_query(self):
        stk, c2b = self._push(), self._echo()
        self._route(c2b)
        self.assertEqual(self._credited(), D("3000"))
        stk = self._reload(stk)
        self.assertEqual((stk.status, stk.mpesa_receipt, stk.result_description),
                         (S.COMPLETED, c2b.trans_id, PAID_BY_C2B))

        self._callback(stk, c2b.trans_id)
        self._query_credit(stk)
        self.assertEqual(self._credited(), D("3000"))

    def test_c2b_credited_before_push_was_paired_then_query(self):
        c2b = self._echo()
        self._route(c2b)                     # no push yet → credited by loan ref
        stk = self._push()
        self._query_credit(stk)
        self.assertEqual(self._credited(), D("3000"))
        self.assertEqual(self._reload(stk).mpesa_receipt, c2b.trans_id)

    def test_wrong_push_paired_lets_go_when_the_real_one_calls_back(self):
        payer = self._push(minutes_ago=2)
        retry = self._push()                 # newer, never paid — C2B pairs with it first
        c2b = self._echo()
        self._route(c2b)
        self.assertEqual(self._reload(retry).mpesa_receipt, c2b.trans_id)

        self._callback(payer, c2b.trans_id)
        self.assertEqual(self._credited(), D("3000"))
        self.assertEqual(self._reload(payer).mpesa_receipt, c2b.trans_id)
        retry = self._reload(retry)
        self.assertEqual((retry.status, retry.mpesa_receipt), (S.PROCESSING, None))

    def test_paybill_payment_paired_with_open_push_then_push_paid_too(self):
        # Member pays by paybill while a push for the same amount is still on
        # their phone, then also completes the push: two payments, two credits.
        stk, c2b = self._push(), self._echo()
        self._route(c2b)
        self._callback(stk, "RCPTOWN001")
        self.assertEqual(self._credited(), D("6000"))
        self.assertEqual(self._reload(stk).mpesa_receipt, "RCPTOWN001")
        self._callback(stk, "RCPTOWN001")            # repeat callback
        self.assertEqual(self._credited(), D("6000"))

    def test_different_amount_is_a_separate_payment(self):
        stk, c2b = self._push("3000"), self._echo("500")
        self._route(c2b)
        self._callback(stk, "RCPT000001")
        self.assertEqual(self._credited(), D("3500"))

    # ── failures land on Unmatched payments, once ──────────────────────────

    def test_crediting_fails_goes_unmatched_and_push_never_credits(self):
        stk, c2b = self._push(), self._echo()
        with mock.patch.object(MpesaConfirmationView, "_process_loan_repayment", side_effect=RuntimeError("db")):
            self._route(c2b)
        self.assertTrue(SuspenseItem.objects.filter(c2b_transaction=c2b).exists())
        self.assertEqual(self._reload(stk).result_description, PAID_BY_C2B_UNMATCHED)

        self._query_credit(stk)
        self._callback(stk, c2b.trans_id)
        self.assertEqual(self._credited(), D("0"))

    def test_loan_closed_between_routing_and_lock_goes_unmatched(self):
        c2b = self._c2b("3000", bill_ref=self.loan.application_ref)
        with mock.patch.object(MpesaConfirmationView, "_process_loan_repayment", return_value=False):
            self._route(c2b)
        self.assertTrue(SuspenseItem.objects.filter(c2b_transaction=c2b).exists())

    def test_repeat_confirmation_never_credits_twice(self):
        c2b = self._c2b("3000", bill_ref="nobody")
        self._route(c2b)
        item = SuspenseItem.objects.get(c2b_transaction=c2b)
        self._act(ReconciliationAction.Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=self.loan)
        self.assertEqual(self._credited(), D("3000"))

        MpesaC2BTransaction.objects.filter(pk=c2b.pk).update(bill_ref_number=self.loan.application_ref)
        c2b.refresh_from_db()
        self._route(c2b)                     # M-Pesa re-sends the confirmation
        self.assertEqual(self._credited(), D("3000"))

        credited = self._echo()
        self._route(credited)
        self._route(credited)
        self.assertEqual(self._credited(), D("6000"))

    def test_sync_with_since_only_recent(self):
        recent = self._c2b("100", bill_ref="nobody", minutes_ago=60)
        old = self._c2b("200", bill_ref="nobody", minutes_ago=60 * 24 * 10)
        recon.sync_unmatched_mpesa(since=timezone.now() - timedelta(days=3))
        self.assertTrue(SuspenseItem.objects.filter(c2b_transaction=recent).exists())
        self.assertFalse(SuspenseItem.objects.filter(c2b_transaction=old).exists())

    def test_sync_skips_echo_of_credited_push(self):
        stk, c2b = self._push(), self._echo()
        self._query_credit(stk)
        MpesaC2BTransaction.objects.filter(pk=c2b.pk).update(created_at=timezone.now() - timedelta(minutes=20))
        recon.sync_unmatched_mpesa()
        self.assertFalse(SuspenseItem.objects.filter(c2b_transaction=c2b).exists())
        self.assertEqual(self._reload(stk).mpesa_receipt, c2b.trans_id)
        self.assertEqual(self._credited(), D("3000"))
