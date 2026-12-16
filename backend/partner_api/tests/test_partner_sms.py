"""
POST /api/v1/partner/sms/: a lender's website texting sign-in codes to people
who aren't clients yet. Ugandan mobiles only, length cap, per-number limit,
charged and logged like any other SMS on the organisation's setup.
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from clients.models import Client as Tenant, PlatformSMSUsage
from partner_api.models import ApiKey, ApiRequestLog, PartnerSms
from partner_api.tests.test_partner_api import _PartnerFixture
from partner_api.views.sms import MAX_LENGTH, ugandan_mobile
from settings.models.tenant_features import TenantFeatures

GATEWAY = "notifications.services.sms_service.SMSService._dispatch"
NOTIFY = "clients.tasks.platform_sms_limit.notify_platform_sms_limit.delay"
CODE = "Your Coffers sign-in code is 482913"


# The platform SMS account (the Brilio sender), and a cache of the test's own.
# Applied per test: the tenant test case's setUpClass skips class-level overrides.
PLATFORM_SMS = override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "partner-sms"}},
    SMS_API_URL="https://sms.test/send", SMS_API_KEY="k", SMS_API_USERNAME="u",
    SMS_SENDER_NAME="BRILIOTECH", SMS_PROVIDER_NAME="intouchvas",
)


class PartnerSmsTests(_PartnerFixture):

    def setUp(self):
        self.enterContext(PLATFORM_SMS)
        super().setUp()
        cache.clear()
        self.key.scopes = self.key.scopes + ["sms:send"]
        self.key.save(update_fields=["scopes"])
        self.tenant_row = Tenant.objects.get(schema_name=self.schema)
        Tenant.objects.filter(pk=self.tenant_row.pk).update(
            trial_ends_at=timezone.now() + timedelta(days=7), platform_sms_limit=50)

    def send(self, phone="+256772123456", message=CODE, **kw):
        return self.call("post", "/sms/", {"phone": phone, "message": message}, **kw)

    def units_used(self):
        return PlatformSMSUsage.objects.filter(client=self.tenant_row).values_list("units", flat=True).first() or 0

    # ── sending ──

    def test_sends_charges_a_unit_and_logs_without_the_code(self):
        with mock.patch(GATEWAY, return_value={"transaction_id": "t1"}) as gw, mock.patch(NOTIFY):
            r = self.send()
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()["phone"], "+256772123456")
        self.assertEqual(gw.call_count, 1)
        self.assertEqual(gw.call_args.args[1:3], ("+256772123456", CODE))
        self.assertEqual(self.units_used(), 1)

        log = PartnerSms.objects.get()
        self.assertEqual((log.api_key, log.phone, log.status, log.units), (self.key, "+256772123456", "sent", 1))
        self.assertNotIn("482913", log.preview)
        self.assertEqual(ApiRequestLog.objects.get().status_code, 202)

    def test_long_unicode_message_counts_every_part(self):
        with mock.patch(GATEWAY, return_value={"transaction_id": "t1"}), mock.patch(NOTIFY):
            r = self.send(message="Karibu 😀 " + "x" * 100)      # non-GSM → 70-char parts
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()["units"], 2)
        self.assertEqual(self.units_used(), 2)

    def test_ugandan_spellings_are_accepted_and_normalised(self):
        for raw, want in [("0772123456", "+256772123456"), ("256772123456", "+256772123456"),
                          ("+256 772 123 456", "+256772123456"), ("0701-234-567", "+256701234567"),
                          ("772123456", "+256772123456")]:
            self.assertEqual(ugandan_mobile(raw), want, raw)

    # ── validation ──

    def test_rejects_non_ugandan_and_malformed_numbers(self):
        with mock.patch(GATEWAY) as gw:
            for phone in ["+254712345678", "0414123456", "07123", "+2567721234567", "hello", ""]:
                r = self.send(phone=phone)
                self.assertEqual(r.status_code, 400, phone)
                self.assertIn("phone", r.json())
        gw.assert_not_called()
        self.assertFalse(PartnerSms.objects.exists())

    def test_caps_message_length(self):
        with mock.patch(GATEWAY) as gw:
            self.assertEqual(self.send(message="x" * (MAX_LENGTH + 1)).status_code, 400)
            self.assertEqual(self.send(message="   ").status_code, 400)
        gw.assert_not_called()

    # ── access ──

    def test_needs_the_sms_send_scope(self):
        key, raw = ApiKey.generate(name="No sms", scopes=["members:read", "members:write"], created_by=self.admin)
        with mock.patch(GATEWAY) as gw:
            r = self.send(raw_key=raw)
        self.assertEqual(r.status_code, 403)
        self.assertIn("sms:send", r.json()["detail"])
        gw.assert_not_called()

    def test_needs_api_access_on_the_plan(self):
        TenantFeatures.objects.update_or_create(pk=1, defaults={"features": {"api_access": False}})
        with mock.patch(GATEWAY) as gw:
            self.assertEqual(self.send().status_code, 403)
        gw.assert_not_called()

    # ── limits ──

    def test_per_number_limit(self):
        with mock.patch(GATEWAY, return_value={"transaction_id": "t"}) as gw, mock.patch(NOTIFY):
            codes = [self.send().status_code for _ in range(4)]
            other = self.send(phone="0752000111").status_code
        self.assertEqual(codes, [202, 202, 202, 429])
        self.assertEqual(other, 202)                     # a different number isn't affected
        self.assertEqual(gw.call_count, 4)
        self.assertEqual(self.units_used(), 4)

    def test_limit_counts_every_spelling_of_a_number_together(self):
        with mock.patch(GATEWAY, return_value={"transaction_id": "t"}), mock.patch(NOTIFY):
            for phone in ("0772123456", "256772123456", "+256772123456"):
                self.assertEqual(self.send(phone=phone).status_code, 202)
            r = self.send(phone="772123456")
        self.assertEqual(r.status_code, 429)
        self.assertTrue(int(r["Retry-After"]) > 0)

    # ── refusals ──

    def test_sms_switched_off_is_409_and_not_charged(self):
        from settings.models.notification_prefferences import NotificationPreferences
        prefs = NotificationPreferences.objects.first() or NotificationPreferences.objects.create()
        NotificationPreferences.objects.filter(pk=prefs.pk).update(sms_enabled=False)
        with mock.patch(GATEWAY) as gw:
            r = self.send()
        self.assertEqual(r.status_code, 409)
        gw.assert_not_called()
        self.assertEqual(self.units_used(), 0)
        self.assertEqual(PartnerSms.objects.get().status, "refused")

    def test_units_used_up_is_402(self):
        Tenant.objects.filter(pk=self.tenant_row.pk).update(platform_sms_limit=1)
        with mock.patch(GATEWAY, return_value={"transaction_id": "t"}) as gw, mock.patch(NOTIFY):
            self.assertEqual(self.send().status_code, 202)
            r = self.send(phone="0722000111")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(gw.call_count, 1)
        self.assertEqual(PartnerSms.objects.filter(status="refused").count(), 1)

    def test_gateway_rejection_is_502_and_refunded(self):
        with mock.patch(GATEWAY, side_effect=RuntimeError("402 insufficient balance")), mock.patch(NOTIFY):
            r = self.send()
        self.assertEqual(r.status_code, 502)
        self.assertEqual(self.units_used(), 0)
        log = PartnerSms.objects.get()
        self.assertEqual((log.status, log.units), ("failed", 0))
        self.assertIn("insufficient balance", log.error)
