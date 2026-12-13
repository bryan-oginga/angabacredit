"""
Bank integrations (banking app), against the Equity/Jenga provider.

Money in: the reference after '#' finds the loan like the M-Pesa paybill; a
duplicate notification posts once; anything unmatched waits in Suspense; a
notification that isn't really from the bank is refused. Money out: a payout
goes through the same checks as B2C, and its result moves the loan exactly
like a B2C result would. With the books on, all of it hits this bank
account's own cash account.
"""
import base64
import json
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory

from banking.models import BankConnection, BankPayout, BankTransaction
from banking.providers.base import IncomingPayment, PayoutResult, ProviderError
from banking.services import payouts
from banking.services.collections import record_incoming
from banking.services.references import parse_reference
from banking.views import BankNotificationView, BankPayoutCallbackView
from finance.models.accounting import LedgerSettings
from finance.models.general_ledger import GeneralLedger
from finance.models.reconciliation import ReconciliationAction, SuspenseItem
from finance.services import accounting_service as acc
from finance.services import reconciliation_service as recon
from loans.models.loan_application import LoanApplication
from loans.services.disbursement_service import LoanDisbursementService
from loans.services.approval_service import LoanApprovalService
from loans.tests.test_accounting import _balance, _LoanFixture

D = Decimal
ACCOUNT = "0170299999999"

_quiet = [
    mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay"),
    mock.patch("loans.tasks.loan_completion_notification.send_loan_completion_notification_task.delay"),
    mock.patch("loans.tasks.disbursement_notification.send_disbursement_sms_task.delay"),
    mock.patch("banking.views._alert"),
]


class _BankFixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)
        self.member.id_number = "30111222"
        self.member.save(update_fields=["id_number"])
        self.conn = BankConnection(provider="equity", label="Equity", account_number=ACCOUNT,
                                   account_name="Mint Mine Finance", short_code="MINT", payouts_enabled=True)
        from banking.providers.equity import EquityJengaProvider
        self.conn.credentials = EquityJengaProvider.prepare_credentials({
            "merchant_code": "1234567", "api_key": "k", "consumer_secret": "s", "environment": "sandbox",
        })
        self.conn.save()
        self._n = 0

    # A Jenga IPN as documented (developer.jengahq.io → Instant Payment Notifications).
    def _ipn(self, amount="3000", bill="MINT#30111222", status="SUCCESS", ref=None, account=ACCOUNT):
        self._n += 1
        return {
            "callbackType": "IPN",
            "customer": {"name": "Acc Borrower", "mobileNumber": "0700000091", "reference": ""},
            "transaction": {
                "date": "2026-11-03 10:15:00", "reference": ref or f"EQ{self._n:010d}", "paymentMode": "MPESA",
                "amount": amount, "currency": "KES", "billNumber": bill, "orderAmount": amount,
                "serviceCharge": 0, "servedBy": "EQ", "additionalInfo": "", "status": status, "remarks": "",
            },
            "bank": {"reference": f"FT{self._n}", "transactionType": "C", "account": account},
        }

    def _post_ipn(self, payload, user=None, password=None):
        user = self.conn.webhook_username if user is None else user
        password = self.conn.webhook_password if password is None else password
        auth = base64.b64encode(f"{user}:{password}".encode()).decode()
        request = RequestFactory().post("/x/", data=json.dumps(payload), content_type="application/json",
                                        HTTP_AUTHORIZATION=f"Basic {auth}")
        return BankNotificationView.as_view()(request, schema_slug=connection.schema_name,
                                              token=self.conn.callback_token)

    def _payment(self, amount="3000", bill="MINT#30111222", ref="EQX1"):
        return IncomingPayment(bank_reference=ref, amount=D(amount), received_at=self._now(), account_reference=bill)

    def _now(self):
        from django.utils import timezone
        return timezone.now()

    def _paid(self, loan):
        return sum((r.amount_paid for r in loan.repayment_schedule.all()), D("0"))

    def _books_on(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def _approved_loan(self, principal="10000", **extra):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D(principal), **extra)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        return loan


class ReferenceTests(_BankFixture):

    def test_parse(self):
        self.assertEqual(parse_reference("MINT#30111222"), "30111222")
        self.assertEqual(parse_reference(" mint # ln26006 "), "LN26006")
        self.assertEqual(parse_reference("0170299999999#ln26006"), "LN26006")
        self.assertEqual(parse_reference("30111222"), "30111222")      # no '#': the whole text
        self.assertEqual(parse_reference(""), "")

    def test_id_number_after_hash_posts_to_the_open_loan(self):
        loan = self._disbursed_loan("10000")
        resp = self._post_ipn(self._ipn("3000", bill="MINT#30111222"))
        self.assertEqual(resp.status_code, 200)
        txn = BankTransaction.objects.get()
        self.assertEqual((txn.status, txn.loan, txn.parsed_reference), ("posted", loan, "30111222"))
        entry = GeneralLedger.objects.get(loan_application=loan, transaction_type="REPAYMENT")
        self.assertEqual((entry.amount, entry.ledger_origin), (D("3000"), f"bank:{self.conn.pk}"))
        self.assertEqual(self._paid(loan), D("3000"))

    def test_loan_number_without_hash_case_insensitive(self):
        loan = self._disbursed_loan("10000")
        self._post_ipn(self._ipn("1000", bill=f" {loan.application_ref.lower()} "))
        self.assertEqual(BankTransaction.objects.get().loan, loan)

    def test_duplicate_transaction_posts_once(self):
        loan = self._disbursed_loan("10000")
        payload = self._ipn("2000", ref="EQDUP0001")
        self._post_ipn(payload)
        resp = self._post_ipn(payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(BankTransaction.objects.count(), 1)
        self.assertEqual(GeneralLedger.objects.filter(loan_application=loan, transaction_type="REPAYMENT").count(), 1)
        self.assertEqual(self._paid(loan), D("2000"))

    def test_unknown_client_goes_to_suspense(self):
        self._post_ipn(self._ipn("1500", bill="MINT#99999999"))
        txn = BankTransaction.objects.get()
        self.assertEqual(txn.status, "suspense")
        item = SuspenseItem.objects.get()
        self.assertEqual((item.source, item.amount, item.bank_transaction, item.account_reference),
                         (SuspenseItem.Source.BANK, D("1500"), txn, "99999999"))
        self.assertEqual((item.payer_phone, item.payer_name, item.receipt), ("0700000091", "Acc Borrower",
                                                                             txn.bank_reference))

    def test_closed_loan_goes_to_suspense(self):
        loan = self._disbursed_loan("10000")
        LoanApplication.objects.filter(pk=loan.pk).update(loan_status="Closed")
        self._post_ipn(self._ipn("500", bill=f"MINT#{loan.application_ref}"))
        self.assertEqual(BankTransaction.objects.get().status, "suspense")
        self.assertFalse(GeneralLedger.objects.filter(transaction_type="REPAYMENT").exists())

    def test_failed_transaction_is_kept_not_posted(self):
        self._disbursed_loan("10000")
        self._post_ipn(self._ipn("500", status="FAILED"))
        self.assertEqual(BankTransaction.objects.get().status, "ignored")
        self.assertFalse(SuspenseItem.objects.exists())
        self.assertFalse(GeneralLedger.objects.filter(transaction_type="REPAYMENT").exists())


class AuthenticationTests(_BankFixture):

    def test_wrong_password_refused(self):
        self._disbursed_loan("10000")
        resp = self._post_ipn(self._ipn(), password="guess")
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(BankTransaction.objects.exists())

    def test_no_auth_refused(self):
        request = RequestFactory().post("/x/", data=json.dumps(self._ipn()), content_type="application/json")
        resp = BankNotificationView.as_view()(request, schema_slug=connection.schema_name,
                                              token=self.conn.callback_token)
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(BankTransaction.objects.exists())

    def test_other_account_refused(self):
        resp = self._post_ipn(self._ipn(account="0999000000000"))
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(BankTransaction.objects.exists())

    def test_signature_verifies_with_the_public_key(self):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        client = self.conn.client()
        sig = base64.b64decode(client.sign("1000.00KES123456789012" + ACCOUNT))
        public = serialization.load_pem_public_key(client.public_details(self.conn.credentials)["public_key"].encode())
        public.verify(sig, ("1000.00KES123456789012" + ACCOUNT).encode(), padding.PKCS1v15(), hashes.SHA256())


class BooksTests(_BankFixture):

    def test_repayment_debits_the_bank_account(self):
        self._books_on()
        loan = self._disbursed_loan("10000")
        record_incoming(self.conn, self._payment("3000", bill="MINT#30111222"))
        self.conn.refresh_from_db()
        code = self.conn.ledger_account_code
        self.assertEqual(code, "1031")
        self.assertEqual(_balance(code), D("3000"))
        self.assertEqual(_balance(acc.MPESA), D("0"))                # not the M-Pesa account

    def test_unmatched_into_suspense_then_assigned(self):
        self._books_on()
        loan = self._disbursed_loan("10000")
        txn, _ = record_incoming(self.conn, self._payment("1200", bill="MINT#00000000", ref="EQS1"))
        self.conn.refresh_from_db()
        self.assertEqual(_balance(self.conn.ledger_account_code), D("1200"))
        self.assertEqual(_balance(acc.SUSPENSE), D("-1200"))

        recon.request_action(kind=ReconciliationAction.Kind.ALLOCATE_TO_LOAN, amount=None, reason="test",
                             requested_by=self.admin, suspense_item=txn.suspense_item, to_loan=loan)
        txn.refresh_from_db()
        self.assertEqual((txn.status, txn.loan), ("allocated", loan))
        self.assertEqual(_balance(acc.SUSPENSE), D("0"))
        self.assertEqual(self._paid(loan), D("1200"))


class PayoutTests(_BankFixture):

    def _disburse(self, loan, destination=None, by=None):
        from loans.services.disbursement_otp import authorize
        authorize(loan, by or self.admin)   # stands in for the confirmed payout code
        return LoanDisbursementService.disburse(
            loan, enqueue=True, disbursed_by=by or self.admin, bank_connection_id=self.conn.pk,
            bank_destination=destination or {"channel": "mobile", "phone": "0700000091"},
        )

    def _send(self, loan, result=None, error=None):
        payout = loan.bank_payouts.get()
        target = "banking.providers.equity.EquityJengaProvider.send_money"
        with mock.patch(target, side_effect=error) if error else mock.patch(target, return_value=result):
            payouts.send(payout.pk)
        payout.refresh_from_db()
        loan.refresh_from_db()
        return payout

    def test_bank_transfer_success_activates_loan_and_books(self):
        self._books_on()
        loan = self._approved_loan("10000")
        loan = self._disburse(loan, {"channel": "bank", "bank_code": "11", "account_number": "0112 3456",
                                     "name": "Acc Borrower"})
        self.assertEqual(loan.loan_status, "Disbursing")
        payout = self._send(loan, PayoutResult(PayoutResult.COMPLETED, "PL123", "0", "ok"))
        self.assertEqual((payout.status, payout.destination_account), ("completed", "01123456"))
        self.assertEqual(loan.loan_status, "Active")
        self.assertTrue(loan.repayment_schedule.exists())
        entry = GeneralLedger.objects.get(loan_application=loan, transaction_type="DISBURSEMENT")
        self.assertEqual((entry.mpesa_receipt, entry.ledger_origin), ("PL123", f"bank:{self.conn.pk}"))
        self.conn.refresh_from_db()
        self.assertEqual(_balance(self.conn.ledger_account_code), -loan.disbursement_amount)

    def test_mobile_payout_completed_by_callback(self):
        loan = self._disburse(self._approved_loan("10000"))
        payout = self._send(loan, PayoutResult(PayoutResult.PROCESSING, "J1", "0", "accepted"))
        self.assertEqual((payout.status, loan.loan_status), ("processing", "Disbursing"))

        body = {"status": True, "code": 0, "message": "success", "transactionReference": "J1",
                "data": {"ResponseCode": 0, "ReceiverMsisdn": "254700000091", "Reference": payout.reference,
                         "ResponseDescription": "Success", "ThirdPartyTranID": "SKD12AB34", "ReceiverName": "ACC"}}
        request = RequestFactory().post("/x/", data=json.dumps(body), content_type="application/json")
        resp = BankPayoutCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                                token=self.conn.callback_token, secret=payout.callback_secret)
        self.assertEqual(resp.status_code, 200)
        payout.refresh_from_db()
        loan.refresh_from_db()
        self.assertEqual((payout.status, payout.bank_transaction_id, loan.loan_status),
                         ("completed", "SKD12AB34", "Active"))
        # A repeated callback changes nothing.
        BankPayoutCallbackView.as_view()(RequestFactory().post("/x/", data=json.dumps(body),
                                                               content_type="application/json"),
                                         schema_slug=connection.schema_name, token=self.conn.callback_token,
                                         secret=payout.callback_secret)
        self.assertEqual(GeneralLedger.objects.filter(loan_application=loan, transaction_type="DISBURSEMENT").count(), 1)

    def test_callback_with_wrong_secret_ignored(self):
        loan = self._disburse(self._approved_loan("10000"))
        self._send(loan, PayoutResult(PayoutResult.PROCESSING))
        request = RequestFactory().post("/x/", data=json.dumps({"status": True}), content_type="application/json")
        resp = BankPayoutCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                                token=self.conn.callback_token, secret="forged")
        self.assertEqual(resp.status_code, 404)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Disbursing")

    def test_rejected_payout_fails_loan_and_can_retry(self):
        loan = self._disburse(self._approved_loan("10000"))
        payout = self._send(loan, PayoutResult(PayoutResult.FAILED, code="400", message="Insufficient funds"))
        self.assertEqual((payout.status, loan.loan_status), ("failed", "Disbursement_Failed"))
        self.assertEqual(loan.disbursement_error_message, "Insufficient funds")
        self.assertFalse(GeneralLedger.objects.filter(loan_application=loan, transaction_type="DISBURSEMENT").exists())

        from loans.services.disbursement_otp import authorize
        authorize(loan, self.admin)
        again = payouts.retry(loan, requested_by=self.admin)
        self.assertNotEqual(again.reference, payout.reference)
        self.assertEqual((again.channel, again.destination_phone), ("mobile", "0700000091"))

    def test_timeout_after_send_is_unconfirmed_never_failed(self):
        loan = self._disburse(self._approved_loan("10000"))
        payout = self._send(loan, error=ProviderError("timeout", code="TIMEOUT", sent=True))
        self.assertEqual((payout.status, loan.loan_status), ("unconfirmed", "Disbursing"))
        with self.assertRaises(ValidationError):                    # no second payout while unsure
            payouts.retry(loan)
        payouts.resolve(payout, outcome="completed", by=self.admin, bank_reference="FT999")
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Active")

    def test_network_error_before_send_fails(self):
        loan = self._disburse(self._approved_loan("10000"))
        payout = self._send(loan, error=ProviderError("no route", code="NETWORK", sent=False))
        self.assertEqual((payout.status, loan.loan_status), ("failed", "Disbursement_Failed"))

    def test_sent_once_only(self):
        loan = self._disburse(self._approved_loan("10000"))
        self._send(loan, PayoutResult(PayoutResult.PROCESSING))
        with mock.patch("banking.providers.equity.EquityJengaProvider.send_money") as send:
            payouts.send(loan.bank_payouts.get().pk)
        send.assert_not_called()

    def test_daily_cap_blocks_before_any_payout(self):
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.daily_disbursement_cap = D("100")
        gov.save()
        loan = self._approved_loan("10000")
        with self.assertRaises(ValidationError):
            self._disburse(loan)
        self.assertFalse(BankPayout.objects.exists())

    def test_maker_checker_blocks(self):
        from tenant_accounts.models.tenant_user import TenantUser
        manager = TenantUser.objects.create_branch_manager(
            first_name="Branch", last_name="Mgr", phone_number="+254700000093",
            email="bank.mgr@example.com", password="TestPass123!",
        )
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("10000"))
        LoanApprovalService.approve(loan, approved_by=manager)
        loan.refresh_from_db()
        with self.assertRaises(ValidationError):
            self._disburse(loan, by=manager)
        self.assertFalse(BankPayout.objects.exists())

    def test_third_party_loan_only_to_a_bank_account(self):
        loan = self._approved_loan("10000", payee_type="third_party", payee_name="Kisumu Boys")
        with self.assertRaises(ValidationError):
            self._disburse(loan)                                     # not to the borrower's M-Pesa
        loan = self._disburse(loan, {"channel": "bank", "bank_code": "68", "account_number": "0123",
                                     "name": "Kisumu Boys High School"})
        self.assertEqual(loan.loan_status, "Disbursing")

    def test_equity_routes_internal_vs_pesalink(self):
        loan = self._disburse(self._approved_loan("10000"), {"channel": "bank", "bank_code": "68",
                                                             "account_number": "0123", "name": "A B"})
        payout = loan.bank_payouts.get()
        client = self.conn.client()
        ok = mock.Mock(status_code=200, json=lambda: {"status": True, "code": 0, "message": "ok",
                                                      "data": {"transactionId": "T1", "status": "SUCCESS"}})
        with mock.patch.object(client, "_token", return_value="tok"), \
                mock.patch("banking.providers.equity.requests.post", return_value=ok) as post:
            result = client.send_money(payout, "https://cb/")
            self.assertTrue(post.call_args.args[0].endswith("/remittance/internalBankTransfer"))
            self.assertEqual(result.status, PayoutResult.COMPLETED)
            payout.destination_bank_code = "11"
            client.send_money(payout, "https://cb/")
            self.assertTrue(post.call_args.args[0].endswith("/remittance/pesalinkacc"))
            payout.channel, payout.destination_phone = "mobile", "+254700000091"
            client.send_money(payout, "https://cb/")
            self.assertTrue(post.call_args.args[0].endswith("/remittance/sendmobile"))
            body = post.call_args.kwargs["json"]
            self.assertEqual(body["destination"]["mobileNumber"], "0700000091")
            self.assertEqual(body["transfer"]["callbackUrl"], "https://cb/")


class ApiTests(_BankFixture):

    def test_credentials_masked_and_kept_on_edit(self):
        from banking.api.serializers import MASK, BankConnectionSerializer
        data = BankConnectionSerializer(self.conn).data
        self.assertEqual(data["credentials"]["api_key"], MASK)
        self.assertEqual(data["credentials"]["merchant_code"], "1234567")
        self.assertIn("BEGIN PUBLIC KEY", data["public_details"]["public_key"])
        self.assertNotIn("private_key_pem", data["credentials"])

        ser = BankConnectionSerializer(self.conn, data={"credentials": {"merchant_code": "7654321", "api_key": MASK,
                                                                        "consumer_secret": ""}}, partial=True)
        self.assertTrue(ser.is_valid(), ser.errors)
        conn = ser.save()
        self.assertEqual(conn.credentials["merchant_code"], "7654321")
        self.assertEqual(conn.credentials["api_key"], "k")
        self.assertEqual(conn.credentials["consumer_secret"], "s")

    def test_unknown_or_coming_soon_bank_rejected(self):
        from banking.api.serializers import BankConnectionSerializer
        for provider in ("nope", "kcb"):
            ser = BankConnectionSerializer(data={"provider": provider, "account_number": "1"})
            self.assertFalse(ser.is_valid())
            self.assertIn("provider", ser.errors)

    def test_missing_required_field(self):
        from banking.api.serializers import BankConnectionSerializer
        ser = BankConnectionSerializer(data={"provider": "equity", "account_number": "222",
                                             "credentials": {"merchant_code": "1"}})
        self.assertFalse(ser.is_valid())
        self.assertIn("api_key", ser.errors["credentials"])
