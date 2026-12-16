"""
MTN MoMo (MoMo Open API) through the banking app.

Payment prompts (Request to Pay): only MTN's own GET of the request posts
money — a callback body claiming success is ignored; a paid prompt posts to
the loan once, however often it's checked. Payouts (Transfer): sent with a
reference fixed by the payout, settled from MTN's GET, 404 long after sending
means no money moved. The books use 1020 MTN Mobile Money. Plus the
Uganda-wide bits: payments in another currency aren't posted, Centenary is
listed but can't be connected yet.
"""
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone

from banking.models import BankConnection, BankPayout, BankTransaction, CollectionRequest
from banking.providers.mtn_momo import payout_reference_id
from banking.services import collection_requests as cr
from banking.services import payouts
from banking.services.polling import poll_due
from banking.tests.test_banking import _BankFixture
from banking.views import BankPayoutCallbackView, CollectionRequestCallbackView
from finance.models.general_ledger import GeneralLedger
from loans.tests.test_accounting import _balance

D = Decimal
CREDS = {
    "environment": "sandbox",
    "collection_subscription_key": "csub", "collection_api_user": "cuser", "collection_api_key": "ckey",
    "disbursement_subscription_key": "dsub", "disbursement_api_user": "duser", "disbursement_api_key": "dkey",
}


class _Resp:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data
        self.content = b"" if data is None else json.dumps(data).encode()
        self.text = self.content.decode()

    def json(self):
        if self._data is None:
            raise ValueError("no body")
        return self._data


class FakeMomo:
    """MTN's API: tokens, accepts requests/transfers, answers GETs from `states`."""

    def __init__(self):
        self.posts = []
        self.gets = []
        self.states = {}       # path suffix → (status, body)
        self.post_status = 202
        self.active = True

    def post(self, url, json=None, headers=None, timeout=None):
        self.posts.append({"url": url, "json": json, "headers": headers or {}})
        if url.endswith("/token/"):
            return _Resp(200, {"access_token": "tok", "expires_in": 3600})
        return _Resp(self.post_status, None if self.post_status == 202 else {"code": "PAYER_NOT_FOUND"})

    def get(self, url, headers=None, timeout=None):
        self.gets.append(url)
        if "/accountholder/" in url:
            return _Resp(200, {"result": self.active})
        for suffix, (status, body) in self.states.items():
            if url.endswith(suffix):
                return _Resp(status, body)
        return _Resp(404, None)

    def last(self, path):
        return [p for p in self.posts if p["url"].endswith(path)][-1]


class _MomoFixture(_BankFixture):

    def setUp(self):
        super().setUp()
        self.momo = FakeMomo()
        for name in ("post", "get"):
            p = mock.patch(f"banking.providers.mtn_momo.requests.{name}", side_effect=getattr(self.momo, name))
            p.start()
            self.addCleanup(p.stop)
        from django.core.cache import cache
        cache.clear()
        self.mtn = BankConnection(provider="mtn_momo", account_number="MOMO-COLL", account_name="Angaba Credit",
                                  payouts_enabled=True)
        self.mtn.credentials = dict(CREDS)
        self.mtn.save()


class RequestToPayTests(_MomoFixture):

    def _paid(self, req, amount="3000", txn="5550001"):
        self.momo.states[f"/requesttopay/{req.id}"] = (200, {
            "amount": amount, "currency": "EUR", "financialTransactionId": txn, "externalId": req.account_reference,
            "payer": {"partyIdType": "MSISDN", "partyId": "256772123456"}, "status": "SUCCESSFUL"})

    def test_prompt_is_sent_as_mtn_expects(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772 123 456")
        call = self.momo.last("/collection/v1_0/requesttopay")
        self.assertEqual(call["headers"]["X-Reference-Id"], str(req.id))
        self.assertEqual(call["headers"]["X-Target-Environment"], "sandbox")
        self.assertEqual(call["headers"]["Ocp-Apim-Subscription-Key"], "csub")
        self.assertNotIn("X-Callback-Url", call["headers"])            # the sandbox never calls back
        self.assertEqual(call["json"]["payer"], {"partyIdType": "MSISDN", "partyId": "256772123456"})
        self.assertEqual((call["json"]["amount"], call["json"]["currency"]), ("3000", "EUR"))
        self.assertEqual(call["json"]["externalId"], loan.application_ref)
        self.assertEqual(req.status, CollectionRequest.Status.PENDING)

    def test_paid_prompt_posts_to_the_loan_once(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self._paid(req)
        req = cr.refresh(req)
        self.assertEqual(req.status, CollectionRequest.Status.COMPLETED)
        self.assertEqual((req.transaction.status, req.transaction.loan_id), ("posted", loan.pk))
        self.assertEqual(self._paid_on(loan), D("3000"))
        # Checked again (callback + poll) — still once.
        cr.refresh(req)
        cr.apply_result(req.pk, req.connection.client().check_request(req))
        self.assertEqual(BankTransaction.objects.filter(connection=self.mtn).count(), 1)
        self.assertEqual(self._paid_on(loan), D("3000"))
        self.assertEqual(cr.status_payload(req)["status"], "completed")

    def _paid_on(self, loan):
        loan.refresh_from_db()
        return sum((r.amount_paid for r in loan.repayment_schedule.all()), D("0"))

    def test_callback_body_is_never_trusted(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self.momo.states[f"/requesttopay/{req.id}"] = (200, {"status": "PENDING"})
        forged = {"financialTransactionId": "X", "externalId": loan.application_ref, "amount": "3000",
                  "currency": "EUR", "status": "SUCCESSFUL"}
        request = RequestFactory().put("/x/", data=json.dumps(forged), content_type="application/json")
        resp = CollectionRequestCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                                       token=self.mtn.callback_token, request_id=req.id)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(BankTransaction.objects.exists())
        # MTN then confirms it: the same callback now posts.
        self._paid(req)
        CollectionRequestCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                                token=self.mtn.callback_token, request_id=req.id)
        self.assertEqual(self._paid_on(loan), D("3000"))

    def test_callback_with_another_connections_token_refused(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self._paid(req)
        request = RequestFactory().post("/x/", data="{}", content_type="application/json")
        resp = CollectionRequestCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                                       token=self.conn.callback_token, request_id=req.id)
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(BankTransaction.objects.exists())

    def test_declined_prompt(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self.momo.states[f"/requesttopay/{req.id}"] = (200, {"status": "FAILED", "reason": "APPROVAL_REJECTED"})
        req = cr.refresh(req)
        self.assertEqual(req.status, CollectionRequest.Status.FAILED)
        payload = cr.status_payload(req)
        self.assertEqual((payload["status"], payload["message"]), ("failed", "The client declined the prompt."))

    def test_rejected_by_mtn_up_front(self):
        loan = self._disbursed_loan("10000")
        self.momo.post_status = 400
        with self.assertRaisesMessage(ValidationError, "isn't registered for MTN MoMo"):
            cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self.assertEqual(CollectionRequest.objects.get().status, CollectionRequest.Status.FAILED)

    def test_checks(self):
        loan = self._disbursed_loan("10000")
        for amount in ("0", "10.5", "999999"):
            with self.assertRaises(ValidationError):
                cr.start(self.mtn, loan, amount=amount, phone="0772123456")
        self.mtn.collections_enabled = False
        self.mtn.save()
        with self.assertRaises(ValidationError):
            cr.start(self.mtn, loan, amount="100", phone="0772123456")
        self.assertFalse(self.momo.posts)          # nothing reached MTN

    def test_poll_settles_open_prompts(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="2000", phone="0772123456")
        CollectionRequest.objects.filter(pk=req.pk).update(created_at=timezone.now() - timedelta(minutes=1))
        self._paid(req, amount="2000")
        poll_due()
        req.refresh_from_db()
        self.assertEqual(req.status, CollectionRequest.Status.COMPLETED)
        self.assertEqual(self._paid_on(loan), D("2000"))

    def test_late_payment_after_expiry_still_posts(self):
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="2000", phone="0772123456")
        CollectionRequest.objects.filter(pk=req.pk).update(created_at=timezone.now() - timedelta(minutes=10))
        self.momo.states[f"/requesttopay/{req.id}"] = (200, {"status": "PENDING"})
        req = cr.refresh(CollectionRequest.objects.get(pk=req.pk))
        self.assertEqual(req.status, CollectionRequest.Status.EXPIRED)
        self._paid(req, amount="2000")
        req = cr.refresh(req)
        self.assertEqual(req.status, CollectionRequest.Status.COMPLETED)
        self.assertEqual(self._paid_on(loan), D("2000"))

    def test_books_use_mtn_mobile_money(self):
        self._books_on()
        loan = self._disbursed_loan("10000")
        before = _balance("1020")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        self._paid(req)
        cr.refresh(req)
        self.assertEqual(_balance("1020") - before, D("3000"))

    def test_live_sends_callback_and_country(self):
        self.mtn.credentials = {**CREDS, "environment": "live", "target_environment": "mtnuganda"}
        self.mtn.save()
        loan = self._disbursed_loan("10000")
        req = cr.start(self.mtn, loan, amount="3000", phone="0772123456")
        call = self.momo.last("/collection/v1_0/requesttopay")
        self.assertTrue(call["url"].startswith("https://proxy.momoapi.mtn.com/"))
        self.assertEqual(call["headers"]["X-Target-Environment"], "mtnuganda")
        self.assertTrue(call["headers"]["X-Callback-Url"].endswith(f"/request/{req.id}/"))


class MomoPayoutTests(_MomoFixture):

    def _disburse(self, loan):
        from loans.services.disbursement_otp import authorize
        from loans.services.disbursement_service import LoanDisbursementService
        authorize(loan, self.admin)
        loan = LoanDisbursementService.disburse(
            loan, enqueue=True, disbursed_by=self.admin, bank_connection_id=self.mtn.pk,
            bank_destination={"channel": "mobile", "phone": "0772123456"},
        )
        payout = loan.bank_payouts.get()
        payouts.send(payout.pk)
        payout.refresh_from_db()
        return payout

    def test_transfer_then_confirmed_activates_loan_on_1020(self):
        self._books_on()
        payout = self._disburse(self._approved_loan("10000"))
        call = self.momo.last("/disbursement/v1_0/transfer")
        self.assertEqual(call["headers"]["X-Reference-Id"], payout_reference_id(payout))
        self.assertEqual(call["json"]["payee"]["partyId"], "256772123456")
        self.assertEqual(payout.status, BankPayout.Status.PROCESSING)
        self.assertEqual(payout.destination_label, "MTN MoMo 0772123456")

        self.momo.states[f"/transfer/{payout_reference_id(payout)}"] = (
            200, {"status": "SUCCESSFUL", "financialTransactionId": "7770001"})
        # The callback's body is ignored; MTN's GET settles it.
        request = RequestFactory().put("/x/", data=json.dumps({"status": "FAILED"}), content_type="application/json")
        BankPayoutCallbackView.as_view()(request, schema_slug=connection.schema_name,
                                         token=self.mtn.callback_token, secret=payout.callback_secret)
        payout.refresh_from_db()
        payout.loan.refresh_from_db()
        self.assertEqual((payout.status, payout.bank_transaction_id, payout.loan.loan_status),
                         ("completed", "7770001", "Active"))
        self.assertEqual(_balance("1020"), -payout.loan.disbursement_amount)

    def test_number_without_momo_fails_before_sending(self):
        self.momo.active = False
        payout = self._disburse(self._approved_loan("10000"))
        self.assertEqual(payout.status, BankPayout.Status.FAILED)
        self.assertFalse([p for p in self.momo.posts if p["url"].endswith("/transfer")])

    def test_unknown_to_mtn_fails_only_after_a_while(self):
        payout = self._disburse(self._approved_loan("10000"))
        client = self.mtn.client()
        self.assertEqual(client.check_payout(payout).status, "processing")
        BankPayout.objects.filter(pk=payout.pk).update(sent_at=timezone.now() - timedelta(minutes=15))
        payout.refresh_from_db()
        self.assertEqual(payouts.refresh_open(self.mtn), 1)
        payout.refresh_from_db()
        payout.loan.refresh_from_db()
        self.assertEqual((payout.status, payout.loan.loan_status), ("failed", "Disbursement_Failed"))

    def test_payouts_need_disbursement_keys(self):
        from banking.api.serializers import BankConnectionSerializer
        creds = {k: v for k, v in CREDS.items() if not k.startswith("disbursement")}
        ser = BankConnectionSerializer(data={"provider": "mtn_momo", "account_number": "M2", "payouts_enabled": True,
                                             "credentials": creds})
        self.assertFalse(ser.is_valid())
        self.assertIn("disbursement_api_key", ser.errors["credentials"])
        ser = BankConnectionSerializer(data={"provider": "mtn_momo", "account_number": "M2", "credentials": creds})
        self.assertTrue(ser.is_valid(), ser.errors)


class UgandaTests(_BankFixture):

    def test_payment_in_another_currency_is_kept_not_posted(self):
        from banking.providers.base import IncomingPayment
        from banking.services.collections import record_incoming
        from settings.models.localization_settings import LocalizationSettings
        loc = LocalizationSettings.objects.first() or LocalizationSettings()
        loc.currency_code = "UGX"
        loc.save()
        loan = self._disbursed_loan("10000")
        kes = IncomingPayment(bank_reference="K1", amount=D("100"), received_at=timezone.now(),
                              account_reference=loan.application_ref, currency="KES")
        txn, _ = record_incoming(self.conn, kes)
        self.assertEqual(txn.status, "ignored")
        ugx = IncomingPayment(bank_reference="U1", amount=D("100"), received_at=timezone.now(),
                              account_reference=loan.application_ref)
        txn, _ = record_incoming(self.conn, ugx)
        self.assertEqual((txn.status, txn.currency), ("posted", "UGX"))

    def test_centenary_listed_but_not_connectable(self):
        from banking.api.serializers import BankConnectionSerializer
        from banking.providers.registry import all_providers, directory_payload
        centenary = next(c for c in all_providers() if c.key == "centenary").describe()
        self.assertEqual((centenary["available"], centenary["requestable"], centenary["countries"]),
                         (False, True, ["UG"]))
        ser = BankConnectionSerializer(data={"provider": "centenary", "account_number": "310000000"})
        self.assertFalse(ser.is_valid())
        keys = {b["key"] for b in directory_payload()}
        self.assertTrue({"equity_ug", "absa_ug", "kcb", "dfcu", "standard_bank",
                         "airtel_money_api", "yo_payments"} <= keys)
        self.assertNotIn("centenary", keys)

    def test_add_payment_provider_lists_mtn_api_and_centenary(self):
        from integrations.payment_providers import providers_payload
        by_key = {p["key"]: p for p in providers_payload()}
        self.assertEqual(by_key["bank:mtn_momo"]["setup_route"], "/integrations/bank-config?provider=mtn_momo")
        self.assertTrue(by_key["bank:mtn_momo"]["live"])
        self.assertFalse(by_key["bank:centenary"]["live"])
        self.assertEqual(by_key["mtn_momo"]["name"], "MTN MoMo")         # the instructions-only entry stays
