"""
A tenant can hold several Daraja paybills. All of them register the same
per-tenant confirmation URL; a payment is accepted when its
BusinessShortCode is one of the tenant's paybills. Outgoing calls and SMS
reminders use the primary paybill.
"""
import json
from unittest import mock

from django.db import connection
from django.db.models import Sum
from django.test import RequestFactory, override_settings

from finance.models.c2b_transactions import MpesaC2BTransaction
from integrations.models.mpesa_config import TenantMpesaConfig
from integrations.views.c2b_callback import MpesaConfirmationView
from loans.tests.test_reconciliation import _ReconFixture

SAFARICOM_IP = "196.201.212.69"


@override_settings(MPESA_ENFORCE_CALLBACK_IPS=True)
class MultiplePaybillTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        self.first = TenantMpesaConfig.objects.create(tenant=self.tenant, shortcode="600000", label="Loans")
        self.second = TenantMpesaConfig.objects.create(tenant=self.tenant, shortcode="600111", label="Savings")
        self.loan = self._disbursed_loan("10000")
        self.factory = RequestFactory()
        patcher = mock.patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, trans_id, shortcode):
        body = {
            "TransactionType": "Pay Bill", "TransID": trans_id, "TransTime": "20261123100000",
            "TransAmount": "1000", "BusinessShortCode": shortcode,
            "BillRefNumber": self.loan.application_ref, "MSISDN": "254700000091",
            "FirstName": "Test", "LastName": "Member",
        }
        request = self.factory.post("/x/", data=json.dumps(body), content_type="application/json",
                                    REMOTE_ADDR="172.20.0.12", HTTP_X_REAL_IP=SAFARICOM_IP)
        return MpesaConfirmationView.as_view()(request, schema_slug=connection.schema_name, token=connection.tenant.mpesa_callback_token)

    def _paid(self):
        return self.loan.repayment_schedule.aggregate(t=Sum("amount_paid"))["t"] or 0

    # ── routing ────────────────────────────────────────────────────────────
    def test_payment_into_second_paybill_is_credited(self):
        self._post("QPB2000001", "600111")
        tx = MpesaC2BTransaction.objects.get(trans_id="QPB2000001")
        self.assertEqual(tx.business_short_code, "600111")
        self.assertEqual(tx.status, "completed")
        self.assertEqual(self._paid(), 1000)
        self.alert.assert_not_called()

    def test_payment_into_primary_paybill_is_credited(self):
        self._post("QPB1000001", "600000")
        self.assertEqual(self._paid(), 1000)

    def test_unknown_shortcode_is_rejected(self):
        self._post("QPBX000001", "999999")
        self.assertFalse(MpesaC2BTransaction.objects.filter(trans_id="QPBX000001").exists())
        self.assertEqual(self._paid(), 0)
        self.alert.assert_called_once()

    # ── primary ────────────────────────────────────────────────────────────
    def test_first_paybill_becomes_primary(self):
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertTrue(self.first.is_primary)
        self.assertFalse(self.second.is_primary)
        self.assertEqual(TenantMpesaConfig.primary(), self.first)

    def test_making_one_primary_demotes_the_other(self):
        self.second.is_primary = True
        self.second.save()
        self.first.refresh_from_db()
        self.assertFalse(self.first.is_primary)
        self.assertEqual(TenantMpesaConfig.primary(), self.second)
        self.assertEqual(TenantMpesaConfig.objects.filter(is_primary=True).count(), 1)

    def test_unsetting_the_only_primary_keeps_it_primary(self):
        self.first.is_primary = False
        self.first.save()
        self.first.refresh_from_db()
        self.assertTrue(self.first.is_primary)

    def test_deleting_primary_promotes_the_remaining_paybill(self):
        self.first.delete()
        self.second.refresh_from_db()
        self.assertTrue(self.second.is_primary)

    def test_every_paybill_shares_the_tenant_callback_url(self):
        self.assertEqual(self.first.c2b_confirmation_url, self.second.c2b_confirmation_url)
