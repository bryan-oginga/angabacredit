"""Automatic IP bans — publicaudit/services/ip_ban.py + IPBanMiddleware."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from publicaudit.models import BannedIP
from publicaudit.services import ip_ban

ATTACKER = "58.187.219.238"
OTHER = "41.90.172.232"
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCMEM)
class IPBanTests(TestCase):

    def setUp(self):
        cache.clear()
        p = patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = p.start()
        self.addCleanup(p.stop)

    def _get(self, path, ip=ATTACKER):
        return self.client.get(path, HTTP_HOST="localhost", HTTP_X_REAL_IP=ip, REMOTE_ADDR="172.20.0.12")

    # ── scanner trap ────────────────────────────────────────────────────
    def test_env_probe_bans_without_sms(self):
        for path in ("/.env.prod", "/api/.env", "/.git/config", "/wp-login.php", "/backup.zip", "/db.sqlite3"):
            with self.subTest(path=path):
                cache.clear()
                BannedIP.objects.all().delete()
                self.assertEqual(self._get(path).status_code, 404)
                self.assertTrue(BannedIP.objects.filter(ip_address=ATTACKER, reason="scanner").exists())
                self.assertEqual(self._get("/").status_code, 403)
        # Scanner bots only show up in the weekly summary, not one SMS each.
        self.alert.assert_not_called()

    def test_normal_paths_do_not_ban(self):
        for path in ("/", "/blog/", "/api/v1/auth/login/", "/robots.txt", "/sitemap.xml",
                     "/.well-known/acme-challenge/x", "/static/css/site.min.css"):
            self._get(path)
        self.assertFalse(BannedIP.objects.exists())

    def test_ban_survives_cache_loss(self):
        self._get("/.env")
        cache.clear()
        self.assertEqual(self._get("/").status_code, 403)
        self.assertEqual(BannedIP.objects.get(ip_address=ATTACKER).blocked_requests, 1)

    def test_other_ips_unaffected(self):
        self._get("/.env")
        self.assertNotEqual(self._get("/", ip=OTHER).status_code, 403)

    def test_protected_ips_never_banned(self):
        for ip in ("127.0.0.1", "172.20.0.12", "10.0.0.5", "196.201.212.69"):
            with self.subTest(ip=ip):
                self._get("/.env", ip=ip)
                self.assertFalse(BannedIP.objects.filter(ip_address=ip).exists())

    def test_allowlist_env(self):
        with patch.dict("os.environ", {"IP_BAN_ALLOWLIST": "41.90.0.0/16"}):
            self._get("/.env", ip=OTHER)
        self.assertFalse(BannedIP.objects.exists())

    def test_expired_ban_not_enforced(self):
        BannedIP.objects.create(ip_address=ATTACKER, reason="manual",
                                expires_at=timezone.now() - timedelta(minutes=1))
        self.assertNotEqual(self._get("/").status_code, 403)

    # ── escalation ──────────────────────────────────────────────────────
    def test_second_lockout_bans(self):
        ip_ban.note_lockout(ATTACKER, "admin@lendpoint.africa")
        self.assertFalse(ip_ban.is_banned(ATTACKER))
        ip_ban.note_lockout(ATTACKER, "info@briliotechnologies.com")
        self.assertTrue(ip_ban.is_banned(ATTACKER))
        self.assertEqual(BannedIP.objects.get().reason, "repeated_lockout")
        self.assertEqual(self.alert.call_args.args[0], "auto_ban")

    def test_member_phone_lockouts_never_ban_shared_carrier_ip(self):
        for phone in ("0712345678", "0722000000", "0733000000"):
            ip_ban.note_lockout(ATTACKER, phone)
        self.assertFalse(ip_ban.is_banned(ATTACKER))

    def test_username_spray_via_real_login_failures_bans(self):
        request = RequestFactory().post("/api/v1/auth/login/", HTTP_X_REAL_IP=ATTACKER)
        for i in range(6):
            authenticate(request, email=f"guess{i}@lendpoint.africa", password="wrong")
        self.assertEqual(BannedIP.objects.get(ip_address=ATTACKER).reason, "username_spray")
        self.assertIn(ATTACKER, self.alert.call_args.args[1])

    def test_same_username_retries_are_not_a_spray(self):
        request = RequestFactory().post("/api/v1/auth/login/", HTTP_X_REAL_IP=ATTACKER)
        for _ in range(4):
            authenticate(request, email="jane@sacco.co.ke", password="typo")
        self.assertFalse(BannedIP.objects.exists())

    # ── commands ────────────────────────────────────────────────────────
    def test_unban_command(self):
        self._get("/.env")
        call_command("unban_ip", ATTACKER, stdout=StringIO())
        self.assertFalse(BannedIP.objects.exists())
        self.assertNotEqual(self._get("/").status_code, 403)

    def test_manual_permanent_ban_and_list(self):
        call_command("ban_ip", OTHER, stdout=StringIO())
        self.assertIsNone(BannedIP.objects.get(ip_address=OTHER).expires_at)
        out = StringIO()
        call_command("list_banned_ips", stdout=out)
        self.assertIn(OTHER, out.getvalue())


class WeeklyBanSummaryTests(TestCase):

    def test_summary_counts_this_weeks_bans_by_reason(self):
        from publicaudit.tasks import build_weekly_summary

        now = timezone.now()
        for i in range(3):
            BannedIP.objects.create(ip_address=f"58.187.219.{i}", reason="scanner",
                                    expires_at=now + timedelta(days=14), blocked_requests=5)
        BannedIP.objects.create(ip_address=OTHER, reason="username_spray", expires_at=now + timedelta(days=3))
        old = BannedIP.objects.create(ip_address="8.8.8.8", reason="scanner", expires_at=now - timedelta(days=1))
        BannedIP.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=10))

        text = build_weekly_summary(now)
        self.assertIn("4 IPs banned (3 scanner bots, 1 username sprays)", text)
        self.assertIn("15 requests blocked", text)
        self.assertIn("4 bans active", text)

    def test_task_sends_one_sms(self):
        from publicaudit.tasks import weekly_ban_summary

        with patch("notifications.services.sms_service.SMSService.send_raw") as send:
            weekly_ban_summary()
        send.assert_called_once()
        self.assertIn("no new bans", send.call_args.kwargs["message"])
