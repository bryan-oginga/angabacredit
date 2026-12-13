"""
Partner API: who can get in (API keys, scopes, revocation, IP allowlist,
rate limit, plan gating), what they can do (clients, loans, repayments),
how the admin controls it, and webhook delivery.

Every API test goes through the real HTTP stack — APITenantMiddleware,
ApiKeyAuthentication, permissions and throttling — not the views directly.
"""
import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import Client, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from finance.models.general_ledger import GeneralLedger
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from partner_api.models import ApiKey, ApiRequestLog, WebhookDelivery, WebhookEndpoint
from partner_api.scopes import SCOPE_KEYS
from partner_api.tasks import deliver_webhook
from partner_api.webhooks import UnsafeWebhookUrl, check_webhook_url, forget_endpoints, sign
from settings.models.tenant_features import TenantFeatures

BASE = "/api/v1/partner"


class _PartnerFixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        forget_endpoints(self.schema)
        TenantFeatures.objects.update_or_create(pk=1, defaults={"features": {"api_access": True}})

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Api", last_name="Admin", phone_number="+254700000300",
            email="api.admin@example.com", password="TestPass123!",
        )
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Loan", last_name="Officer", phone_number="+254700000301",
            email="officer@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Jane", last_name="Borrower", phone_number="+254700000302",
            ),
            credit_score=90, loan_limit=Decimal("100000.00"), is_activated=True,
        )
        self.product = LoanProduct.objects.create(
            name="Api Product", interest_rate=Decimal("20.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("1000"), minimum_credit_score=0, legal_fee_rate=Decimal("0.00"),
            processing_fee=Decimal("0.00"),
        )
        self.key, self.raw = ApiKey.generate(name="Main app", scopes=list(SCOPE_KEYS), created_by=self.admin)

    # ── helpers ──
    def call(self, method, path, payload=None, raw_key=None, tenant=None, **extra):
        headers = {
            "HTTP_X_TENANT": tenant or self.schema,
            "HTTP_HOST": "localhost",
            "HTTP_X_FORWARDED_PROTO": "https",
        }
        if raw_key is not False:
            headers["HTTP_AUTHORIZATION"] = f"Api-Key {raw_key or self.raw}"
        headers.update(extra)
        kwargs = {"content_type": "application/json"}
        if payload is not None:
            kwargs["data"] = json.dumps(payload)
        return getattr(Client(), method)(f"{BASE}{path}", **kwargs, **headers)

    def staff_call(self, method, path, tenant_user, payload=None):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        kwargs = {"content_type": "application/json"}
        if payload is not None:
            kwargs["data"] = json.dumps(payload)
        return getattr(Client(), method)(
            path, **kwargs,
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def disbursed_loan(self, principal="10000"):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal(principal),
        )
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        return loan


class AccessControlTests(_PartnerFixture):

    def test_no_key_is_401(self):
        self.assertEqual(self.call("get", "/ping/", raw_key=False).status_code, 401)

    def test_wrong_key_is_401_and_logged(self):
        bad = f"lp_live_{self.key.prefix}_not-the-secret"
        r = self.call("get", "/ping/", raw_key=bad)
        self.assertEqual(r.status_code, 401)
        log = ApiRequestLog.objects.get()
        self.assertEqual((log.key_prefix, log.status_code, log.api_key), (self.key.prefix, 401, None))

    def test_valid_key_pings_and_is_logged(self):
        r = self.call("get", "/ping/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["key"]["prefix"], self.key.prefix)
        log = ApiRequestLog.objects.get()
        self.assertEqual((log.api_key, log.status_code), (self.key, 200))
        self.key.refresh_from_db()
        self.assertIsNotNone(self.key.last_used_at)

    def test_x_api_key_header_also_works(self):
        r = self.call("get", "/ping/", raw_key=False, HTTP_X_API_KEY=self.raw)
        self.assertEqual(r.status_code, 200)

    def test_key_cannot_reach_staff_api(self):
        r = Client().get("/api/v1/members/", HTTP_AUTHORIZATION=f"Api-Key {self.raw}",
                         HTTP_X_TENANT=self.schema, HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(r.status_code, 401)

    def test_staff_jwt_cannot_reach_partner_api(self):
        r = self.staff_call("get", f"{BASE}/ping/", self.admin)
        self.assertEqual(r.status_code, 401)

    def test_key_from_this_tenant_rejected_on_public_schema(self):
        r = self.call("get", "/ping/", tenant="public")
        self.assertIn(r.status_code, (401, 403))

    def test_revoked_key_is_401(self):
        self.key.revoked_at = timezone.now()
        self.key.save()
        r = self.call("get", "/ping/")
        self.assertEqual(r.status_code, 401)
        self.assertIn("revoked", r.json()["detail"])

    def test_expired_key_is_401(self):
        self.key.expires_at = timezone.now() - timedelta(minutes=1)
        self.key.save()
        self.assertEqual(self.call("get", "/ping/").status_code, 401)

    def test_key_dies_with_its_admin(self):
        self.admin.is_active = False
        self.admin.save()
        self.assertEqual(self.call("get", "/ping/").status_code, 401)

    def test_ip_allowlist(self):
        self.key.allowed_ips = ["41.90.1.1"]
        self.key.save()
        self.assertEqual(self.call("get", "/ping/", HTTP_X_REAL_IP="10.0.0.9").status_code, 401)
        self.assertEqual(self.call("get", "/ping/", HTTP_X_REAL_IP="41.90.1.1").status_code, 200)

    def test_scope_is_enforced_per_method(self):
        _, raw = ApiKey.generate(name="Read only", scopes=["members:read"], created_by=self.admin)
        self.assertEqual(self.call("get", "/members/", raw_key=raw).status_code, 200)
        r = self.call("post", "/members/", {"first_name": "A", "last_name": "B",
                                            "phone_number": "0711000111"}, raw_key=raw)
        self.assertEqual(r.status_code, 403)
        self.assertIn("members:write", r.json()["detail"])
        self.assertEqual(self.call("get", "/loans/", raw_key=raw).status_code, 403)

    def test_plan_without_api_access_is_403(self):
        TenantFeatures.objects.filter(pk=1).update(features={"api_access": False})
        r = self.call("get", "/ping/")
        self.assertEqual(r.status_code, 403)
        self.assertIn("api_access", r.json()["detail"])

    def test_rate_limit_per_key(self):
        _, raw = ApiKey.generate(name="Slow", scopes=["members:read"], created_by=self.admin,
                                 rate_limit_per_minute=2)
        codes = [self.call("get", "/ping/", raw_key=raw).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class MemberTests(_PartnerFixture):

    def test_register_member(self):
        r = self.call("post", "/members/", {
            "first_name": "Peter", "last_name": "Otieno", "phone_number": "0711222333",
            "id_number": "30111222", "external_ref": "APP-42", "credit_score": 70, "loan_limit": "20000",
        })
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body["external_ref"], "APP-42")
        self.assertEqual(body["phone_number"], "+254711222333")

        again = self.call("post", "/members/", {
            "first_name": "P", "last_name": "O", "phone_number": "0711222444", "external_ref": "APP-42",
        })
        self.assertEqual(again.status_code, 409)

    def test_duplicate_phone_is_400(self):
        r = self.call("post", "/members/", {"first_name": "X", "last_name": "Y", "phone_number": "0700000302"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("phone_number", r.json())

    def test_lookup_by_phone_and_update(self):
        r = self.call("get", "/members/?phone=0700000302")
        self.assertEqual(r.json()["count"], 1)
        r = self.call("patch", f"/members/{self.member.pk}/", {"loan_limit": "5000", "town": "Thika"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["loan_limit"], r.json()["town"]), ("5000.00", "Thika"))

    def test_cannot_change_protected_fields(self):
        r = self.call("patch", f"/members/{self.member.pk}/", {"is_activated": False})
        self.assertEqual(r.status_code, 400)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_activated)


class LoanTests(_PartnerFixture):

    def test_submit_application_lands_pending(self):
        r = self.call("post", "/loans/", {
            "member_id": self.member.pk, "product_id": self.product.pk,
            "principal_amount": "5000", "external_ref": "LN-1",
        })
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["loan_status"], "Pending")
        self.assertEqual(r.json()["external_ref"], "LN-1")

    def test_cannot_set_own_pricing(self):
        r = self.call("post", "/loans/", {
            "member_id": self.member.pk, "product_id": self.product.pk,
            "principal_amount": "5000", "interest_rate": "1",
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn("interest_rate", r.json())

    def test_over_limit_rejected(self):
        r = self.call("post", "/loans/", {
            "member_id": self.member.pk, "product_id": self.product.pk, "principal_amount": "500000",
        })
        self.assertEqual(r.status_code, 400)

    def test_products_and_loan_detail_with_schedule(self):
        self.assertEqual(self.call("get", "/products/").json()[0]["id"], self.product.pk)
        loan = self.disbursed_loan()
        r = self.call("get", f"/loans/{loan.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["schedule"]), 4)


class RepaymentTests(_PartnerFixture):

    def test_post_repayment_and_retry_is_safe(self):
        loan = self.disbursed_loan("10000")
        before = loan.outstanding_balance
        payload = {"amount": "3000", "payment_date": str(date.today()),
                   "payment_method": "mpesa", "reference": "QWE123RTY"}
        r = self.call("post", f"/loans/{loan.pk}/repayments/", payload)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Decimal(r.json()["outstanding_balance"]), before - Decimal("3000"))

        again = self.call("post", f"/loans/{loan.pk}/repayments/", payload)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(GeneralLedger.objects.filter(reference="QWE123RTY").count(), 1)

        listed = self.call("get", f"/loans/{loan.pk}/repayments/").json()
        self.assertEqual(listed["count"], 1)
        audit = loan.audit_logs.filter(event_type="repayment").latest("created_at")
        self.assertEqual(audit.metadata["source"], "partner_api")

    def test_reference_required(self):
        loan = self.disbursed_loan()
        r = self.call("post", f"/loans/{loan.pk}/repayments/",
                      {"amount": "100", "payment_date": str(date.today()), "payment_method": "cash"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("reference", r.json())

    def test_cannot_repay_pending_loan(self):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"))
        r = self.call("post", f"/loans/{loan.pk}/repayments/", {
            "amount": "100", "payment_date": str(date.today()), "payment_method": "cash", "reference": "R1"})
        self.assertEqual(r.status_code, 400)


class ManagementTests(_PartnerFixture):

    def test_admin_creates_key_shown_once(self):
        r = self.staff_call("post", f"{BASE}/manage/keys/", self.admin,
                            {"name": "Mobile app", "scopes": ["loans:read", "members:read"]})
        self.assertEqual(r.status_code, 201, r.content)
        raw = r.json()["key"]
        self.assertTrue(raw.startswith("lp_live_"))
        self.assertEqual(self.call("get", "/loans/", raw_key=raw).status_code, 200)

        listed = self.staff_call("get", f"{BASE}/manage/keys/", self.admin).json()
        self.assertTrue(all("key" not in k for k in listed))
        self.assertNotIn(raw, json.dumps(listed))

    def test_revoke_takes_effect_immediately(self):
        r = self.staff_call("post", f"{BASE}/manage/keys/{self.key.pk}/revoke/", self.admin)
        self.assertEqual(r.json()["status"], "revoked")
        self.assertEqual(self.call("get", "/ping/").status_code, 401)

    def test_bad_scope_rejected(self):
        r = self.staff_call("post", f"{BASE}/manage/keys/", self.admin, {"name": "x", "scopes": ["loans:approve"]})
        self.assertEqual(r.status_code, 400)

    def test_non_admin_staff_cannot_manage(self):
        r = self.staff_call("get", f"{BASE}/manage/keys/", self.officer)
        self.assertEqual(r.status_code, 403)

    def test_request_log_visible_to_admin(self):
        self.call("get", "/ping/")
        logs = self.staff_call("get", f"{BASE}/manage/logs/?key={self.key.pk}", self.admin).json()
        self.assertEqual(logs["count"], 1)

    @override_settings(DEBUG=True)
    def test_create_webhook_returns_secret_once(self):
        r = self.staff_call("post", f"{BASE}/manage/webhooks/", self.admin,
                            {"url": "http://localhost:9999/hook", "events": ["loan.approved"]})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["secret"].startswith("whsec_"))
        listed = self.staff_call("get", f"{BASE}/manage/webhooks/", self.admin).json()
        self.assertNotIn("secret", listed[0])


class WebhookTests(_PartnerFixture):

    def setUp(self):
        super().setUp()
        self.endpoint = WebhookEndpoint.objects.create(
            url="https://hooks.example.com/lp", secret="whsec_test",
            events=["loan.approved", "loan.disbursed", "repayment.received", "member.created"],
            created_by=self.admin,
        )
        forget_endpoints(self.schema)

    def test_lifecycle_events_are_queued(self):
        with mock.patch("partner_api.tasks.deliver_webhook.delay") as delay, \
                self.captureOnCommitCallbacks(execute=True):
            loan = self.disbursed_loan()
        events = list(WebhookDelivery.objects.order_by("created_at").values_list("event", flat=True))
        self.assertIn("loan.approved", events)
        self.assertIn("loan.disbursed", events)
        self.assertNotIn("loan.created", events)          # not subscribed
        self.assertEqual(delay.call_count, len(events))
        approved = WebhookDelivery.objects.get(event="loan.approved")
        self.assertEqual(approved.payload["data"]["loan"]["id"], loan.pk)

    def test_repayment_event_from_partner_api(self):
        loan = self.disbursed_loan()
        with mock.patch("partner_api.tasks.deliver_webhook.delay"), \
                self.captureOnCommitCallbacks(execute=True):
            self.call("post", f"/loans/{loan.pk}/repayments/", {
                "amount": "500", "payment_date": str(date.today()), "payment_method": "cash", "reference": "W1"})
        d = WebhookDelivery.objects.get(event="repayment.received")
        self.assertEqual(d.payload["data"]["repayment"]["amount"], "500.00")

    def test_no_events_without_api_access(self):
        TenantFeatures.objects.filter(pk=1).update(features={"api_access": False})
        with mock.patch("partner_api.tasks.deliver_webhook.delay"), self.captureOnCommitCallbacks(execute=True):
            self.disbursed_loan()
        self.assertFalse(WebhookDelivery.objects.exists())

    def _delivery(self):
        return WebhookDelivery.objects.create(
            endpoint=self.endpoint, event="loan.approved", payload={"event": "loan.approved", "data": {}})

    def test_delivery_is_signed_and_succeeds(self):
        d = self._delivery()
        with mock.patch("partner_api.webhooks.check_webhook_url"), \
                mock.patch("partner_api.tasks.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, text="ok")
            deliver_webhook(self.schema, str(d.id))
        d.refresh_from_db()
        self.assertEqual((d.status, d.attempts, d.response_code), ("succeeded", 1, 200))

        kwargs = post.call_args.kwargs
        sig = kwargs["headers"]["X-LendPoint-Signature"]
        t = sig.split(",")[0][2:]
        expected = hmac.new(b"whsec_test", f"{t}.{kwargs['data']}".encode(), hashlib.sha256).hexdigest()
        self.assertEqual(sig, f"t={t},v1={expected}")
        self.assertFalse(kwargs["allow_redirects"])

    def test_failure_schedules_retry_then_gives_up(self):
        d = self._delivery()
        with mock.patch("partner_api.webhooks.check_webhook_url"), \
                mock.patch("partner_api.tasks.requests.post") as post, \
                mock.patch("partner_api.tasks.deliver_webhook.apply_async") as retry:
            post.return_value = mock.Mock(status_code=500, text="boom")
            deliver_webhook(self.schema, str(d.id))
            d.refresh_from_db()
            self.assertEqual((d.status, d.attempts), ("pending", 1))
            self.assertEqual(retry.call_args.kwargs["countdown"], 60)

            WebhookDelivery.objects.filter(pk=d.pk).update(attempts=len(WebhookDelivery.RETRY_DELAYS))
            deliver_webhook(self.schema, str(d.id))
        d.refresh_from_db()
        self.endpoint.refresh_from_db()
        self.assertEqual(d.status, "failed")
        self.assertEqual(self.endpoint.consecutive_failures, 1)

    def test_signature_helper(self):
        self.assertEqual(sign("s", "{}", 1), "t=1,v1=" + hmac.new(b"s", b"1.{}", hashlib.sha256).hexdigest())


class WebhookUrlSafetyTests(_MigratedTenantTestCase):

    @override_settings(DEBUG=False)
    def test_internal_addresses_rejected(self):
        for url in ("http://example.com/hook", "https://127.0.0.1/hook", "https://localhost/hook",
                    "https://169.254.169.254/latest/meta-data", "https://10.0.0.5/hook", "not a url"):
            with self.subTest(url=url), self.assertRaises(UnsafeWebhookUrl):
                check_webhook_url(url)

    @override_settings(DEBUG=False)
    def test_public_https_allowed(self):
        with mock.patch("partner_api.webhooks.socket.getaddrinfo",
                        return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            check_webhook_url("https://example.com/hook")
