"""
An M-Pesa config can be a Buy Goods till instead of a paybill. A till
collects only: its payments carry no account number (matched by the payer's
phone), STK prompts go out as CustomerBuyGoodsOnline, SMS reminders quote the
till, and disbursements fall back to a paybill.
"""
import json
from unittest import mock

from django.db import connection
from django.db.models import Sum
from django.test import RequestFactory, override_settings

from finance.models.c2b_transactions import MpesaC2BTransaction
from integrations.api.serializers.mpesa_config_serializer import TenantMpesaConfigSerializer
from integrations.models.mpesa_config import TenantMpesaConfig
from integrations.services.mpesa_service import MpesaClient
from integrations.views.c2b_callback import MpesaConfirmationView
from loans.services.repayment_reminder_service import payment_instruction
from loans.tests.test_reconciliation import _ReconFixture

SAFARICOM_IP = "196.201.212.69"


@override_settings(MPESA_ENFORCE_CALLBACK_IPS=True)
class MpesaTillTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        self.till = TenantMpesaConfig.objects.create(
            tenant=self.tenant, account_type="till", shortcode="7000001", till_number="5123456",
        )
        self.loan = self._disbursed_loan("10000")
        self.factory = RequestFactory()
        patcher = mock.patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, trans_id, shortcode, msisdn):
        body = {
            "TransactionType": "Buy Goods", "TransID": trans_id, "TransTime": "20261123100000",
            "TransAmount": "1000", "BusinessShortCode": shortcode,
            "BillRefNumber": "", "MSISDN": msisdn,
            "FirstName": "Test", "LastName": "Member",
        }
        request = self.factory.post("/x/", data=json.dumps(body), content_type="application/json",
                                    REMOTE_ADDR="172.20.0.12", HTTP_X_REAL_IP=SAFARICOM_IP)
        return MpesaConfirmationView.as_view()(request, schema_slug=connection.schema_name, token=connection.tenant.mpesa_callback_token)

    def _paid(self):
        return self.loan.repayment_schedule.aggregate(t=Sum("amount_paid"))["t"] or 0

    # ── collections ────────────────────────────────────────────────────────
    def test_till_payment_matched_by_phone(self):
        phone = self.loan.applicant.tenant_user.phone_number
        self._post("QTL1000001", "7000001", phone)
        self.assertEqual(MpesaC2BTransaction.objects.get(trans_id="QTL1000001").status, "completed")
        self.assertEqual(self._paid(), 1000)
        self.alert.assert_not_called()

    def test_callback_carrying_the_till_number_is_accepted(self):
        self._post("QTL1000002", "5123456", "254799999999")
        self.assertTrue(MpesaC2BTransaction.objects.filter(trans_id="QTL1000002").exists())
        self.alert.assert_not_called()

    # ── outgoing ───────────────────────────────────────────────────────────
    def test_stk_push_uses_buy_goods(self):
        client = MpesaClient(self.till)
        with mock.patch.object(client, "get_access_token", return_value="t"), \
             mock.patch.object(client.session, "post") as post:
            post.return_value.json.return_value = {}
            client.stk_push_request("0712345678", 100, "LN1")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["TransactionType"], "CustomerBuyGoodsOnline")
        self.assertEqual(payload["BusinessShortCode"], "7000001")
        self.assertEqual(payload["PartyB"], "5123456")

    def test_till_cannot_send_money(self):
        with self.assertRaises(ValueError):
            MpesaClient(self.till).send_money("0712345678", 100, "LN1")

    def test_disbursement_uses_a_paybill_not_the_primary_till(self):
        self.assertIsNone(TenantMpesaConfig.for_disbursement())
        paybill = TenantMpesaConfig.objects.create(
            tenant=self.tenant, shortcode="600000", initiator_name="api", initiator_password="x",
        )
        self.assertEqual(TenantMpesaConfig.primary(), self.till)
        self.assertEqual(TenantMpesaConfig.for_disbursement(), paybill)

    def test_reminders_quote_the_till(self):
        self.assertEqual(payment_instruction(connection.schema_name), (True, "5123456"))

    # ── form validation ────────────────────────────────────────────────────
    def _validate(self, data):
        request = mock.Mock(tenant=self.tenant)
        return TenantMpesaConfigSerializer(data=data, context={"request": request})

    def test_till_needs_no_initiator_and_store_defaults_to_till(self):
        s = self._validate({
            "account_type": "till", "till_number": "5999999",
            "consumer_key": "k", "consumer_secret": "s", "stk_passkey": "p",
        })
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["shortcode"], "5999999")

    def test_paybill_still_needs_initiator(self):
        s = self._validate({
            "shortcode": "600222", "consumer_key": "k", "consumer_secret": "s", "stk_passkey": "p",
        })
        self.assertFalse(s.is_valid())
        self.assertIn("initiator_name", s.errors)

    def test_duplicate_till_rejected(self):
        s = self._validate({
            "account_type": "till", "till_number": "5123456", "shortcode": "7000009",
            "consumer_key": "k", "consumer_secret": "s", "stk_passkey": "p",
        })
        self.assertFalse(s.is_valid())
        self.assertIn("till_number", s.errors)
