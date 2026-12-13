# loans/tests/test_c2b_source_ip.py
"""
2026-11-19: an attacker signed up a trial tenant and POSTed forged C2B
confirmations at /integrations/c2b/confirmation/<slug>/. The slug is the
public subdomain and the paybill shortcode is public, so only the source
IP separates Safaricom from anyone else. A confirmation from outside
Safaricom's ranges must be saved but never credit a loan.
"""
import json
from unittest import mock

from django.db import connection
from django.db.models import Sum
from django.test import RequestFactory, SimpleTestCase, override_settings

from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger
from finance.models.reconciliation import SuspenseItem
from integrations.views.c2b_callback import MpesaConfirmationView
from lendpoint.common.client_ip import get_client_ip
from loans.tests.test_reconciliation import _ReconFixture

SAFARICOM_IP = "196.201.212.69"
ATTACKER_IP = "58.187.219.238"
NGINX_IP = "172.20.0.12"


@override_settings(MPESA_ENFORCE_CALLBACK_IPS=True)
class C2bSourceIpTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        from integrations.models.mpesa_config import TenantMpesaConfig
        TenantMpesaConfig.objects.create(tenant=self.tenant, shortcode="600000")
        self.loan = self._disbursed_loan("10000")
        self.factory = RequestFactory()
        patcher = mock.patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, trans_id, real_ip, forwarded_for=None):
        body = {
            "TransactionType": "Pay Bill", "TransID": trans_id, "TransTime": "20261119020000",
            "TransAmount": "11000", "BusinessShortCode": "600000",
            "BillRefNumber": self.loan.application_ref, "MSISDN": "254700000091",
            "FirstName": "Test", "LastName": "Member",
        }
        meta = {"REMOTE_ADDR": NGINX_IP, "HTTP_X_REAL_IP": real_ip}
        if forwarded_for:
            meta["HTTP_X_FORWARDED_FOR"] = forwarded_for
        request = self.factory.post("/x/", data=json.dumps(body), content_type="application/json", **meta)
        return MpesaConfirmationView.as_view()(request, schema_slug=connection.schema_name, token=connection.tenant.mpesa_callback_token)

    def _paid(self):
        return self.loan.repayment_schedule.aggregate(t=Sum("amount_paid"))["t"] or 0

    def test_forged_confirmation_is_held_not_credited(self):
        self._post("QFORGEREP1", ATTACKER_IP)

        tx = MpesaC2BTransaction.objects.get(trans_id="QFORGEREP1")
        self.assertEqual(tx.status, "pending")
        self.assertFalse(tx.is_validated)
        self.assertEqual(self._paid(), 0)
        self.assertFalse(GeneralLedger.objects.filter(mpesa_receipt="QFORGEREP1").exists())
        self.assertFalse(SuspenseItem.objects.filter(c2b_transaction=tx).exists())
        self.alert.assert_called_once()

    def test_spoofed_forwarded_for_does_not_pass(self):
        # nginx appends the real IP; the caller-chosen first entry is ignored.
        self._post("QSPOOF1", ATTACKER_IP, forwarded_for=f"{SAFARICOM_IP}, {ATTACKER_IP}")
        self.assertEqual(self._paid(), 0)

    def test_forged_resend_cannot_overwrite_a_real_transaction(self):
        self._post("QREAL1", SAFARICOM_IP)
        paid = self._paid()
        self._post("QREAL1", ATTACKER_IP)
        tx = MpesaC2BTransaction.objects.get(trans_id="QREAL1")
        self.assertEqual(tx.status, "completed")
        self.assertEqual(self._paid(), paid)

    def test_safaricom_confirmation_is_credited(self):
        self._post("QREAL2", SAFARICOM_IP)
        self.assertGreater(self._paid(), 0)
        self.alert.assert_not_called()

    # ── Callback URL token (newer tenants) ──────────────────────────────────

    def _post_with_token(self, trans_id, token):
        body = {"TransactionType": "Pay Bill", "TransID": trans_id, "TransTime": "20261129020000",
                "TransAmount": "11000", "BusinessShortCode": "600000",
                "BillRefNumber": self.loan.application_ref, "MSISDN": "254700000091"}
        request = self.factory.post("/x/", data=json.dumps(body), content_type="application/json",
                                    REMOTE_ADDR=NGINX_IP, HTTP_X_REAL_IP=SAFARICOM_IP)
        kwargs = {"schema_slug": connection.schema_name}
        if token is not None:
            kwargs["token"] = token
        return MpesaConfirmationView.as_view()(request, **kwargs)

    def test_new_tenant_urls_carry_a_random_token(self):
        from integrations.models.mpesa_config import TenantMpesaConfig
        token = self.tenant.mpesa_callback_token
        self.assertEqual(len(token), 32)
        cfg = TenantMpesaConfig.objects.get(shortcode="600000")
        for url in (cfg.c2b_confirmation_url, cfg.c2b_validation_url, cfg.stk_callback_url,
                    cfg.b2c_callback_url, cfg.b2c_timeout_url):
            self.assertTrue(url.endswith(f"/{connection.schema_name}/{token}/"), url)

    def test_guessed_url_is_ignored_even_from_safaricom_ip(self):
        res = self._post_with_token("QGUESS1", None)            # name only, no token
        self.assertEqual(res.status_code, 200)                  # looks accepted to the caller…
        res = self._post_with_token("QGUESS2", "0" * 32)        # wrong token
        self.assertEqual(res.status_code, 200)
        self.assertFalse(MpesaC2BTransaction.objects.filter(trans_id__in=["QGUESS1", "QGUESS2"]).exists())
        self.assertEqual(self._paid(), 0)                       # …but nothing is saved or credited
        self.alert.assert_called()

    def test_older_tenant_without_token_keeps_its_url(self):
        from clients.models import Client
        Client.objects.filter(pk=self.tenant.pk).update(mpesa_callback_token="")
        self._post_with_token("QLEGACY1", None)
        self.assertGreater(self._paid(), 0)

    @override_settings(MPESA_ENFORCE_CALLBACK_IPS=False)
    def test_enforcement_can_be_switched_off_for_sandbox(self):
        self._post("QSANDBOX1", ATTACKER_IP)
        self.assertGreater(self._paid(), 0)


class ClientIpTests(SimpleTestCase):
    """The IP axes locks on and callbacks are checked against."""

    def setUp(self):
        self.factory = RequestFactory()

    def test_uses_nginx_real_ip_not_container_address(self):
        request = self.factory.get("/", REMOTE_ADDR=NGINX_IP, HTTP_X_REAL_IP=ATTACKER_IP)
        self.assertEqual(get_client_ip(request), ATTACKER_IP)

    def test_ignores_caller_supplied_forwarded_for(self):
        request = self.factory.get("/", REMOTE_ADDR=NGINX_IP, HTTP_X_REAL_IP=ATTACKER_IP,
                                   HTTP_X_FORWARDED_FOR=f"{SAFARICOM_IP}, {ATTACKER_IP}")
        self.assertEqual(get_client_ip(request), ATTACKER_IP)

    def test_falls_back_to_remote_addr_without_nginx(self):
        request = self.factory.get("/", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(get_client_ip(request), "127.0.0.1")

    def test_axes_uses_it(self):
        from axes.helpers import get_client_ip_address
        request = self.factory.get("/", REMOTE_ADDR=NGINX_IP, HTTP_X_REAL_IP=ATTACKER_IP)
        self.assertEqual(get_client_ip_address(request), ATTACKER_IP)
