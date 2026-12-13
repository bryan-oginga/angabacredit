# loans/tests/test_kopokopo.py
"""
Kopo Kopo, through the M-Pesa pipelines (integrations.services.kopokopo_payments).

Payloads follow api-docs.kopokopo.com. Money in: a signed till payment
matches a loan by the payer's phone (or its hash) like a paybill payment, an
unknown payer waits on Unmatched payments, a forged or foreign-till
notification is refused, and nothing is credited twice (duplicate webhooks,
polling replays, the STK result arriving as both callback and till payment).
Money out: Send Money moves the loan exactly like a B2C result; an unclear
send is left for staff, never retried blind. With the books on, all of it
hits the Kopo Kopo cash account, not the M-Pesa float.
"""
import hashlib
import json
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone

from finance.models.accounting import LedgerSettings
from finance.models.b2c_transactions import MpesaB2CTransaction as B2C
from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger
from finance.models.mpesa_stk_transaction import MpesaSTKTransaction as STK
from finance.models.reconciliation import SuspenseItem
from finance.services import accounting_service as acc
from integrations.models.kopokopo_config import TenantKopoKopoConfig
from integrations.services import kopokopo_payments as k2
from integrations.services.kopokopo_service import KopoKopoError, sign, verify_signature
from integrations.views.kopokopo_webhooks import KopoKopoCallbackView
from loans.models.loan_application import LoanApplication
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from loans.tests.test_accounting import _balance
from loans.tests.test_reconciliation import _ReconFixture
from ussd.tasks.process_stk_repayment import process_stk_repayment_task

D = Decimal
API_KEY = "k2-api-key"
TILL = "555555"
BORROWER = "+254700000091"          # self.member's phone (_LoanFixture)

_quiet = [
    mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay"),
    mock.patch("loans.tasks.loan_completion_notification.send_loan_completion_notification_task.delay"),
    mock.patch("loans.tasks.disbursement_notification.send_disbursement_sms_task.delay"),
    mock.patch("integrations.views.kopokopo_webhooks._alert"),
]


def _run_now(**kwargs):
    return process_stk_repayment_task(**kwargs)


class _K2Fixture(_ReconFixture):

    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)
        self.alert = mock.patch("integrations.services.kopokopo_payments._alert").start()
        self.addCleanup(mock.patch.stopall)
        self.stk_now = mock.patch("ussd.tasks.process_stk_repayment.process_stk_repayment_task.delay",
                                  side_effect=_run_now).start()
        self.config = TenantKopoKopoConfig.objects.create(
            client_id="cid", client_secret="secret", api_key=API_KEY, till_number=TILL, payouts_enabled=True,
        )
        self._refs = 0

    # ── payloads (shapes from the Kopo Kopo docs) ────────────────────────────

    def _ref(self):
        self._refs += 1
        return f"OJM6Q1W{self._refs:03d}"

    def _buygoods(self, amount="3000", phone=BORROWER, ref=None, till=TILL, hashed=None, status="Received",
                  topic="buygoods_transaction_received", rid=None):
        ref = ref or self._ref()
        resource = {
            "id": rid or f"res-{ref}", "amount": f"{D(amount):.1f}", "status": status, "system": "Lipa Na M-PESA",
            "currency": "KES", "reference": ref, "till_number": till,
            "origination_time": timezone.now().isoformat(), "sender_first_name": "Acc",
            "sender_last_name": "Borrower", "sender_middle_name": None,
        }
        if phone:
            resource["sender_phone_number"] = phone
        if hashed:
            resource["hashed_sender_phone"] = hashed
        return {"topic": topic, "id": "evt-1", "created_at": "2026-11-10T10:43:20+03:00",
                "event": {"type": "Buygoods Transaction", "resource": resource}, "_links": {}}

    def _post(self, kind, payload, signature=None):
        body = json.dumps(payload)
        sig = sign(API_KEY, body.encode()) if signature is None else signature
        request = RequestFactory().post(f"/integrations/kopokopo/x/{kind}/", data=body,
                                        content_type="application/json", HTTP_X_KOPOKOPO_SIGNATURE=sig)
        return KopoKopoCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                              token=self.config.callback_token, kind=kind)

    def _credited(self, loan):
        return self._paid(loan)

    def _books_on(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)


# ─────────────────────────────────────────────────────────────────────────────

class SignatureTests(_K2Fixture):

    def test_hmac_sha256_with_the_api_key(self):
        body = b'{"topic":"x"}'
        self.assertTrue(verify_signature(API_KEY, body, sign(API_KEY, body)))
        self.assertFalse(verify_signature(API_KEY, body, sign("other-key", body)))
        self.assertFalse(verify_signature(API_KEY, body + b" ", sign(API_KEY, body)))
        self.assertFalse(verify_signature(API_KEY, body, ""))

    def test_forged_payment_refused(self):
        self._disbursed_loan("10000")
        r = self._post("payments", self._buygoods(), signature="0" * 64)
        self.assertEqual(r.status_code, 401)
        self.assertFalse(MpesaC2BTransaction.objects.exists())

    def test_signature_with_client_secret_accepted(self):
        """Kopo Kopo support says the client secret signs webhooks; the docs say the API key. Both work."""
        body = json.dumps(self._buygoods())
        r = self._post("payments", json.loads(body), signature=sign("secret", body.encode()))
        self.assertEqual(r.status_code, 200)

    def test_missing_signature_refused(self):
        r = self._post("payments", self._buygoods(), signature="")
        self.assertEqual(r.status_code, 401)
        self.assertFalse(MpesaC2BTransaction.objects.exists())

    def test_payment_for_another_till_refused(self):
        r = self._post("payments", self._buygoods(till="999999"))
        self.assertEqual(r.status_code, 401)
        self.assertFalse(MpesaC2BTransaction.objects.exists())
        self.assertTrue(self.config.owns_till("K555555"))       # K-numbers match with or without the K


class TillPaymentTests(_K2Fixture):

    def test_payer_phone_matches_the_loan(self):
        loan = self._disbursed_loan("10000")
        r = self._post("payments", self._buygoods("3000", ref="QKP0000001"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._credited(loan), D("3000"))
        c2b = MpesaC2BTransaction.objects.get(trans_id="QKP0000001")
        self.assertEqual((c2b.provider, c2b.transaction_type, c2b.bill_ref_number), ("kopokopo", "Buy Goods", ""))
        entry = GeneralLedger.objects.get(mpesa_receipt="QKP0000001", transaction_type="REPAYMENT")
        self.assertEqual(entry.ledger_origin, "kopokopo_c2b")

    def test_hashed_phone_only_still_matches(self):
        loan = self._disbursed_loan("10000")
        hashed = hashlib.sha256(b"254700000091").hexdigest()
        self._post("payments", self._buygoods("3000", phone=None, hashed=hashed))
        self.assertEqual(self._credited(loan), D("3000"))

    def test_account_number_if_kopokopo_sends_one(self):
        """A Kopo Kopo paybill payment naming the loan matches by reference, whoever pays."""
        loan = self._disbursed_loan("10000")
        payload = self._buygoods("3000", phone="+254711111111")
        payload["event"]["resource"]["account_number"] = loan.application_ref
        self._post("payments", payload)
        self.assertEqual(self._credited(loan), D("3000"))

    def test_unknown_payer_waits_on_unmatched(self):
        loan = self._disbursed_loan("10000")
        self._post("payments", self._buygoods("3000", phone="+254799999999", ref="QKP0000002"))
        self.assertEqual(self._credited(loan), D("0"))
        item = SuspenseItem.objects.get(c2b_transaction__trans_id="QKP0000002")
        self.assertEqual(item.status, SuspenseItem.Status.OPEN)

    def test_duplicate_webhook_credits_once(self):
        loan = self._disbursed_loan("10000")
        payload = self._buygoods("3000", ref="QKP0000003")
        self._post("payments", payload)
        self._post("payments", payload)
        self.assertEqual(self._credited(loan), D("3000"))
        self.assertEqual(MpesaC2BTransaction.objects.filter(trans_id="QKP0000003").count(), 1)
        self.assertEqual(GeneralLedger.objects.filter(mpesa_receipt="QKP0000003").count(), 1)

    def test_collections_off_keeps_payment_for_staff(self):
        self.config.collections_enabled = False
        self.config.save()
        loan = self._disbursed_loan("10000")
        self._post("payments", self._buygoods("3000", ref="QKP0000004"))
        self.assertEqual(self._credited(loan), D("0"))
        self.assertTrue(SuspenseItem.objects.filter(c2b_transaction__trans_id="QKP0000004").exists())

    def test_reversal_alerts_staff_and_changes_nothing(self):
        loan = self._disbursed_loan("10000")
        self._post("payments", self._buygoods("3000", ref="QKP0000005"))
        r = self._post("payments", self._buygoods("3000", ref="QKP0000005", status="Reversed",
                                                   topic="buygoods_transaction_reversed"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._credited(loan), D("3000"))
        self.alert.assert_called_once()

    def test_polling_replay_is_idempotent(self):
        loan = self._disbursed_loan("10000")
        self._post("payments", self._buygoods("3000", ref="QKP0000006"))
        missed = self._buygoods("1000", ref="QKP0000007")["event"]["resource"]
        seen = self._buygoods("3000", ref="QKP0000006")["event"]["resource"]
        poll = {"data": {"id": "poll-1", "type": "polling", "attributes": {
            "status": "Success", "transactions": [
                {"type": "Buygoods Transaction", "resource": seen},
                {"type": "Buygoods Transaction", "resource": missed},
            ]}}}
        r = self._post("poll", poll)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._credited(loan), D("4000"))
        self.assertEqual(GeneralLedger.objects.filter(mpesa_receipt="QKP0000006").count(), 1)


class BooksTests(_K2Fixture):

    def test_repayment_and_unmatched_use_the_kopokopo_account(self):
        self._books_on()
        self._disbursed_loan("10000")
        self._post("payments", self._buygoods("3000"))
        self._post("payments", self._buygoods("1200", phone="+254799999999"))
        self.assertEqual(_balance(acc.KOPOKOPO), D("4200"))
        self.assertEqual(_balance(acc.MPESA), D("0"))
        self.assertEqual(_balance(acc.SUSPENSE), D("-1200"))


# ─────────────────────────────────────────────────────────────────────────────

class StkTests(_K2Fixture):

    def setUp(self):
        super().setUp()
        self.config.use_for_stk = True
        self.config.save()
        self.loan = self._disbursed_loan("10000")

    def _push(self, amount="3000"):
        from integrations.services.mpesa_stk_service import MpesaSTKService
        with mock.patch("integrations.services.kopokopo_payments.KopoKopoClient.stk_push",
                        return_value="ip-1") as push:
            stk = MpesaSTKService.initiate_stk_push(
                member_id=self.member.pk, loan_id=self.loan.pk, amount=D(amount), phone_number="254700000091",
                repayment_type="partial", schema_name=connection.schema_name,
            )
        self.push_call = push.call_args
        return stk

    def _result(self, status="Success", receipt="QSTK000001", errors=None, stk_id=None, amount="3000"):
        resource = None if status != "Success" else {
            "id": "r1", "reference": receipt, "origination_time": timezone.now().isoformat(),
            "sender_phone_number": BORROWER, "amount": f"{D(amount):.1f}", "currency": "KES",
            "till_number": TILL, "system": "Lipa Na M-PESA", "status": "Received",
            "sender_first_name": "Acc", "sender_middle_name": None, "sender_last_name": "Borrower"}
        return {"data": {"id": "ip-1", "type": "incoming_payment", "attributes": {
            "initiation_time": "2026-11-10T09:24:48+03:00", "status": status,
            "event": {"type": "Incoming Payment Request", "resource": resource, "errors": errors},
            "metadata": {"stk_id": stk_id, "loan": self.loan.application_ref}, "_links": {}}}}

    def test_push_goes_through_kopokopo(self):
        stk = self._push()
        self.assertEqual((stk.provider, stk.status, stk.checkout_request_id), ("kopokopo", "PROCESSING", "ip-1"))
        kwargs = self.push_call.kwargs
        self.assertEqual(kwargs["metadata"], {"stk_id": str(stk.pk), "loan": self.loan.application_ref})
        self.assertTrue(kwargs["callback_url"].endswith(f"/{self.config.callback_token}/stk/"))

    def test_success_credits_with_the_real_receipt(self):
        stk = self._push()
        r = self._post("stk", self._result(stk_id=str(stk.pk)))
        self.assertEqual(r.status_code, 200)
        stk.refresh_from_db()
        self.assertEqual((stk.status, stk.mpesa_receipt), ("COMPLETED", "QSTK000001"))
        self.assertEqual(self._credited(self.loan), D("3000"))
        entry = GeneralLedger.objects.get(mpesa_receipt="QSTK000001", transaction_type="REPAYMENT")
        self.assertEqual(entry.ledger_origin, "kopokopo_stk")

    def test_failure_marks_push_failed(self):
        stk = self._push()
        self._post("stk", self._result("Failed", errors=["Request cancelled by user"], stk_id=str(stk.pk)))
        stk.refresh_from_db()
        self.assertEqual((stk.status, stk.result_code), ("FAILED", 1032))
        self.assertEqual(self._credited(self.loan), D("0"))

    def test_result_naming_another_push_is_ignored(self):
        self._push()
        self._post("stk", self._result(stk_id="00000000-0000-0000-0000-000000000000"))
        self.assertEqual(self._credited(self.loan), D("0"))

    def test_stk_result_then_till_echo_credits_once(self):
        stk = self._push()
        self._post("stk", self._result(stk_id=str(stk.pk)))
        self._post("payments", self._buygoods("3000", ref="QSTK000001"))
        self.assertEqual(self._credited(self.loan), D("3000"))

    def test_till_echo_then_stk_result_credits_once(self):
        stk = self._push()
        self._post("payments", self._buygoods("3000", ref="QSTK000001"))
        stk.refresh_from_db()
        self.assertEqual((stk.status, stk.mpesa_receipt), ("COMPLETED", "QSTK000001"))
        self._post("stk", self._result(stk_id=str(stk.pk)))
        self.assertEqual(self._credited(self.loan), D("3000"))
        self.assertEqual(GeneralLedger.objects.filter(mpesa_receipt="QSTK000001").count(), 1)

    def test_status_query_settles_a_lost_callback(self):
        from integrations.services.stk_status import reconcile_pending
        stk = self._push()
        STK.objects.filter(pk=stk.pk).update(created_at=timezone.now() - timezone.timedelta(seconds=60))
        stk.refresh_from_db()
        with mock.patch("integrations.services.kopokopo_service.KopoKopoClient.incoming_payment",
                        return_value=self._result(stk_id=str(stk.pk))):
            reconcile_pending(stk, log_label="test")
        stk.refresh_from_db()
        self.assertEqual((stk.status, stk.mpesa_receipt), ("COMPLETED", "QSTK000001"))
        self.assertEqual(self._credited(self.loan), D("3000"))


# ─────────────────────────────────────────────────────────────────────────────

class PayoutTests(_K2Fixture):

    SEND = "integrations.services.kopokopo_payments.KopoKopoClient.send_money"

    def _approved(self, principal="10000", **extra):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D(principal), **extra)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        return loan

    def _disburse(self, loan, destination=None):
        from loans.services.disbursement_otp import authorize
        authorize(loan, self.admin)   # stands in for the confirmed payout code
        return LoanDisbursementService.disburse(loan, enqueue=True, disbursed_by=self.admin, via_kopokopo=True,
                                                kopokopo_destination=destination)

    def _send(self, loan, *, returns="sm-1", error=None):
        txn = loan.mpesa_b2c_transactions.order_by("-created_at").first()
        patch = mock.patch(self.SEND, side_effect=error) if error else mock.patch(self.SEND, return_value=returns)
        with patch as send:
            k2.send_payout(txn.pk)
        txn.refresh_from_db()
        loan.refresh_from_db()
        self.sent = send
        return txn

    def _result(self, txn, status="Transferred", receipt="QCL160124A7", errors=None):
        return {"data": {"id": txn.conversation_id or "sm-1", "type": "send_money", "attributes": {
            "status": "Processed" if status == "Transferred" else status, "created_at": "2026-11-10T20:05:46+03:00",
            "source_identifier": None, "currency": "KES", "errors": None,
            "transfer_batches": [{"status": status, "amount": str(txn.amount), "disbursements": [{
                "amount": str(txn.amount), "errors": errors, "status": status,
                "destination_type": txn.destination_type, "origination_time": "2026-11-10T20:22:59+03:00",
                "transaction_reference": receipt if status == "Transferred" else None}]}],
            "metadata": {"lendpoint_id": txn.originator_conversation_id}, "_links": {}}}}

    def test_success_activates_loan_and_books(self):
        self._books_on()
        loan = self._disburse(self._approved("10000"))
        self.assertEqual(loan.loan_status, "Disbursing")
        txn = self._send(loan)
        self.assertEqual((txn.provider, txn.status, txn.conversation_id), ("kopokopo", "PROCESSING", "sm-1"))
        dest = self.sent.call_args.kwargs["destination"]
        self.assertEqual((dest["type"], dest["phone_number"], dest["network"]),
                         ("mobile_wallet", "254700000091", "Safaricom"))
        self.assertIsInstance(dest["amount"], int)

        self.assertEqual(self._post("payout", self._result(txn)).status_code, 200)
        txn.refresh_from_db()
        loan.refresh_from_db()
        self.assertEqual((txn.status, txn.transaction_receipt), ("COMPLETED", "QCL160124A7"))
        self.assertEqual(loan.loan_status, "Active")
        self.assertTrue(loan.repayment_schedule.exists())
        entry = GeneralLedger.objects.get(loan_application=loan, transaction_type="DISBURSEMENT")
        self.assertEqual((entry.mpesa_receipt, entry.ledger_origin), ("QCL160124A7", "kopokopo_b2c"))
        self.assertEqual(_balance(acc.KOPOKOPO), -txn.amount)
        self.assertEqual(_balance(acc.MPESA), D("0"))

    def test_duplicate_result_posts_once(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan)
        self._post("payout", self._result(txn))
        self._post("payout", self._result(txn))
        self.assertEqual(GeneralLedger.objects.filter(loan_application=loan,
                                                      transaction_type="DISBURSEMENT").count(), 1)

    def test_failed_result_fails_the_loan(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan)
        self._post("payout", self._result(txn, status="Failed", errors=["Insufficient balance"]))
        txn.refresh_from_db()
        loan.refresh_from_db()
        self.assertEqual(txn.status, "FAILED")
        self.assertEqual(loan.loan_status, "Disbursement_Failed")
        self.assertIn("Insufficient balance", loan.disbursement_error_message)
        self.assertFalse(GeneralLedger.objects.filter(loan_application=loan, transaction_type="DISBURSEMENT").exists())

    def test_rejected_request_fails_straight_away(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan, error=KopoKopoError("Destination type can't be blank", status=400))
        self.assertEqual((txn.status, loan.loan_status), ("FAILED", "Disbursement_Failed"))

    def test_timeout_is_unconfirmed_then_staff_resolve(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan, error=KopoKopoError("read timed out", sent=True))
        self.assertEqual((txn.status, loan.loan_status), ("PROCESSING", "Disbursing"))
        self.assertIn("didn't confirm", loan.disbursement_error_message)
        with self.assertRaises(ValidationError):
            k2.resolve_payout(txn, outcome="completed", receipt="")
        k2.resolve_payout(txn, outcome="completed", receipt="QCLMANUAL1")
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Active")
        self.assertTrue(GeneralLedger.objects.filter(mpesa_receipt="QCLMANUAL1").exists())

    def test_sending_twice_pays_once(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan)
        with mock.patch(self.SEND) as again:
            k2.send_payout(txn.pk)
        again.assert_not_called()

    def test_status_sweep_settles_a_lost_callback(self):
        loan = self._disburse(self._approved())
        txn = self._send(loan)
        B2C.objects.filter(pk=txn.pk).update(created_at=timezone.now() - timezone.timedelta(minutes=10))
        with mock.patch("integrations.services.kopokopo_payments.KopoKopoClient.send_money_status",
                        return_value=self._result(txn)):
            self.assertEqual(k2.sweep_payouts(), 1)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Active")

    def test_retry_after_failure_sends_to_the_same_place(self):
        loan = self._disburse(self._approved())
        first = self._send(loan, error=KopoKopoError("Insufficient balance", status=400))
        loan.refresh_from_db()
        from loans.services.disbursement_otp import authorize
        authorize(loan, self.admin)
        second = k2.retry_payout(loan)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual((second.destination_type, second.phone_number, second.status),
                         ("mobile", "254700000091", "INITIATED"))

    def test_school_paybill_payee(self):
        loan = self._approved("10000", payee_type="third_party", payee_name="Kisumu Boys",
                              payee_channel="paybill", payee_account="123456", payee_reference="KB/2231")
        loan = self._disburse(loan)
        txn = self._send(loan)
        dest = self.sent.call_args.kwargs["destination"]
        self.assertEqual((dest["type"], dest["paybill_number"], dest["paybill_account_number"]),
                         ("paybill", "123456", "KB/2231"))
        self.assertIn("paybill 123456 acc KB/2231", txn.destination_label)

    def test_bank_payee_refused(self):
        loan = self._approved("10000", payee_type="third_party", payee_name="Supplier Ltd",
                              payee_channel="bank", payee_account="0112345")
        with self.assertRaises(ValidationError):
            self._disburse(loan)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Approved")

    def test_payouts_off_refused(self):
        self.config.payouts_enabled = False
        self.config.save()
        with self.assertRaises(ValidationError):
            self._disburse(self._approved())


class PaybillTests(_K2Fixture):
    """
    A Kopo Kopo paybill: same webhook, but `reference` is the account the
    customer typed (Kopo Kopo support, 9 Nov 2026), so payments are keyed on
    Kopo Kopo's transaction id and matched on that account first.
    """

    def setUp(self):
        super().setUp()
        self.config.account_type = "paybill"
        self.config.save()
        self.loan = self._disbursed_loan("10000")

    def test_account_names_the_loan_whoever_pays(self):
        self._post("payments", self._buygoods("3000", phone="+254711111111", ref=self.loan.application_ref,
                                              rid="k2-tx-1"))
        self.assertEqual(self._credited(self.loan), D("3000"))
        c2b = MpesaC2BTransaction.objects.get(trans_id="k2-tx-1")
        self.assertEqual((c2b.bill_ref_number, c2b.transaction_type), (self.loan.application_ref, "Pay Bill"))

    def test_two_payments_with_the_same_account_both_post(self):
        self._post("payments", self._buygoods("3000", ref=self.loan.application_ref, rid="k2-tx-2"))
        self._post("payments", self._buygoods("3000", ref=self.loan.application_ref, rid="k2-tx-3"))
        self.assertEqual(self._credited(self.loan), D("6000"))

    def test_duplicate_webhook_posts_once(self):
        payload = self._buygoods("3000", ref=self.loan.application_ref, rid="k2-tx-4")
        self._post("payments", payload)
        self._post("payments", payload)
        self.assertEqual(self._credited(self.loan), D("3000"))

    def test_unknown_account_falls_back_to_the_phone(self):
        self._post("payments", self._buygoods("3000", ref="SOMETHING-ELSE", rid="k2-tx-5"))
        self.assertEqual(self._credited(self.loan), D("3000"))

    def test_prompts_need_an_online_payments_account(self):
        from integrations.api.views.kopokopo import KopoKopoConfigSerializer
        ser = KopoKopoConfigSerializer(self.config, data={"use_for_stk": True}, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("stk_till_number", ser.errors)
        ser = KopoKopoConfigSerializer(self.config, data={"use_for_stk": True, "stk_till_number": "K000000"},
                                       partial=True)
        self.assertTrue(ser.is_valid(), ser.errors)
