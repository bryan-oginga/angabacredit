"""Support desk (publicaudit/services/support.py) + the lockout-escalation fix."""
from unittest.mock import patch

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from publicaudit.models import AllowedIP, BannedIP, SecurityAlert
from publicaudit.services import ip_ban, support

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
OFFICE = "102.203.209.31"
EMAIL = "owner@lender.test"


@override_settings(CACHES=LOCMEM)
class LockoutEscalationTests(TestCase):
    def setUp(self):
        cache.clear()
        p = patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        p.start()
        self.addCleanup(p.stop)

    def test_retry_while_still_locked_does_not_ban(self):
        # Basiima, 2026-12-02: axes fired a second lockout 12s after the
        # first, for the same person — that alone banned the office for 3 days.
        ip_ban.note_lockout(OFFICE, EMAIL)
        ip_ban.note_lockout(OFFICE, EMAIL)
        self.assertFalse(BannedIP.objects.filter(ip_address=OFFICE).exists())

    def test_lockouts_for_two_usernames_still_ban(self):
        ip_ban.note_lockout(OFFICE, EMAIL)
        ip_ban.note_lockout(OFFICE, "someone.else@lender.test")
        self.assertTrue(BannedIP.objects.filter(ip_address=OFFICE, reason="repeated_lockout").exists())

    def test_allowlisted_office_is_never_banned(self):
        AllowedIP.objects.create(network="102.203.209.0/24")
        self.assertTrue(ip_ban.is_protected(OFFICE))
        self.assertFalse(ip_ban.ban(OFFICE, "repeated_lockout"))


@override_settings(CACHES=LOCMEM)
class SupportUnlockTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create(email=EMAIL, tenant_schema="nosuchtenant", phone_number="+256770646521")

    def _attempt(self, ip=OFFICE, username=EMAIL):
        return AccessAttempt.objects.create(
            username=username, ip_address=ip, user_agent="t", failures_since_start=6, attempt_time=timezone.now(),
            get_data="", post_data="", http_accept="", path_info="/api/v1/auth/login/")

    def test_unlock_clears_attempts_and_their_lockout_ban_only(self):
        self._attempt(username=EMAIL.upper())  # axes stores the username as typed
        BannedIP.objects.create(ip_address=OFFICE, reason="repeated_lockout", detail=f"2 lockouts in 24h: {EMAIL}")
        BannedIP.objects.create(ip_address="45.1.1.1", reason="scanner", detail=f"GET /.env {EMAIL}")

        result = support.unlock(self.user)

        self.assertEqual(result["attempts_cleared"], 1)
        self.assertEqual(result["unbanned_ips"], [OFFICE])
        self.assertFalse(AccessAttempt.objects.exists())
        self.assertTrue(BannedIP.objects.filter(ip_address="45.1.1.1").exists())

    def test_lookup_flags_locked_and_banned(self):
        self._attempt()
        BannedIP.objects.create(ip_address=OFFICE, reason="repeated_lockout", detail=EMAIL)
        [row] = support.lookup(EMAIL)
        self.assertTrue(row["locked"])
        self.assertEqual([b["ip"] for b in row["bans"]], [OFFICE])

    def test_clear_codes_drops_rate_limits(self):
        cache.set(f"pin_login_count:{self.user.phone_number}", 5)
        cache.set(f"login_otp_sends:{self.user.tenant_schema}:{self.user.pk}", 3)
        support.clear_codes(self.user)
        self.assertIsNone(cache.get(f"pin_login_count:{self.user.phone_number}"))
        self.assertIsNone(cache.get(f"login_otp_sends:{self.user.tenant_schema}:{self.user.pk}"))


@override_settings(CACHES=LOCMEM)
class SecurityAlertStorageTests(TestCase):
    @patch("notifications.services.sms_service.SMSService.send_raw")
    def test_alert_is_stored_with_ip_and_username(self, _sms):
        from lendpoint.common.security_alerts import SecurityAlertService
        cache.clear()
        SecurityAlertService.alert("account_lockout", f"username={EMAIL} ip={OFFICE}", key="k")
        SecurityAlertService.alert("account_lockout", f"username={EMAIL} ip={OFFICE}", key="k")
        rows = list(SecurityAlert.objects.order_by("pk"))
        self.assertEqual([(r.ip, r.username, r.suppressed) for r in rows],
                         [(OFFICE, EMAIL, False), (OFFICE, EMAIL, True)])


class DeliveryLogTests(TestCase):
    def test_redact_masks_secrets_digits_and_link_tokens(self):
        from publicaudit.services.delivery_log import redact
        out = redact("Your login: https://x.test/reset-password?uid=MjI&token=abc-123 Password: Ab12Cd Code 482913")
        for secret in ("Ab12Cd", "482913", "abc-123", "MjI"):
            self.assertNotIn(secret, out)

    def test_failed_sms_is_recorded_with_the_error(self):
        from types import SimpleNamespace
        from notifications.services.sms_service import SMSService
        from publicaudit.models import DeliveryLog
        cfg = SimpleNamespace(api_endpoint="x", api_key="k", sender_id="BRILIOTECH", username="", provider_name="Intouch VAS")
        with patch.object(SMSService, "_get_system_config", return_value=cfg), \
             patch.object(SMSService, "_dispatch", side_effect=RuntimeError("route not enabled")):
            with self.assertRaises(RuntimeError):
                SMSService().send_raw("+256770646521", "hello")
        row = DeliveryLog.objects.get()
        self.assertEqual((row.status, row.recipient, row.provider), ("failed", "+256770646521", "Intouch VAS"))
        self.assertIn("route not enabled", row.error)

    def test_explicit_international_number_works_from_any_schema(self):
        from notifications.services.sms_service import SMSService
        svc = SMSService()
        with patch.object(SMSService, "_get_dial_code", return_value="254"):
            self.assertEqual(svc.normalize_phone("+256770646521"), "+256770646521")
            self.assertEqual(svc.normalize_phone("0712345678"), "+254712345678")
            with self.assertRaises(ValueError):
                svc.normalize_phone("256770646521")  # no "+": ambiguous, still refused
