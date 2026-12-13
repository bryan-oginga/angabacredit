"""
Regression coverage for SECURITY_AUDIT.md #5: B2C/STK/timeout callbacks
have no way to verify the request actually came from Safaricom (no
signature, and no official Safaricom-published IP list exists to check
against — confirmed via web search, not assumed). Closed as
logging-only visibility rather than IP blocking, since a wrong/incomplete
allowlist would silently drop real M-Pesa payment confirmations.
"""
from django.test import TestCase, RequestFactory

from integrations.utils.mpesa_helpers import log_callback_source_ip


class CallbackSourceIpLoggingTests(TestCase):

    def setUp(self):
        self.factory = RequestFactory()

    def test_logs_info_for_ip_within_safaricom_ranges(self):
        # 196.201.212.x is where every real production callback comes from.
        for ip in ("196.201.212.69", "196.201.214.55"):
            request = self.factory.post("/", REMOTE_ADDR=ip)
            with self.assertLogs("integrations.utils.mpesa_helpers", level="INFO") as captured:
                self.assertTrue(log_callback_source_ip(request, "Test Callback", "acme"))
            self.assertTrue(any("Safaricom range" in m for m in captured.output))

    def test_logs_warning_for_ip_outside_commonly_cited_ranges(self):
        request = self.factory.post("/", REMOTE_ADDR="8.8.8.8")
        with self.assertLogs("integrations.utils.mpesa_helpers", level="WARNING") as captured:
            log_callback_source_ip(request, "Test Callback", "acme")
        self.assertTrue(any("OUTSIDE" in m for m in captured.output))

    def test_never_raises_for_malformed_or_missing_ip(self):
        request = self.factory.post("/")
        request.META.pop("REMOTE_ADDR", None)
        log_callback_source_ip(request, "Test Callback", "acme")  # must not raise

        request2 = self.factory.post("/", HTTP_X_FORWARDED_FOR="not-an-ip")
        log_callback_source_ip(request2, "Test Callback", "acme")  # must not raise

    def test_uses_nginx_real_ip_not_caller_supplied_forwarded_for(self):
        # The first X-Forwarded-For entry is whatever the caller sent, so a
        # forger could claim a Safaricom IP. nginx's X-Real-IP is the truth.
        request = self.factory.post(
            "/", REMOTE_ADDR="172.20.0.12", HTTP_X_REAL_IP="58.187.219.238",
            HTTP_X_FORWARDED_FOR="196.201.213.10, 58.187.219.238",
        )
        with self.assertLogs("integrations.utils.mpesa_helpers", level="WARNING") as captured:
            self.assertFalse(log_callback_source_ip(request, "Test Callback", "acme"))
        self.assertTrue(any("58.187.219.238" in m for m in captured.output))
