from django.test import SimpleTestCase

from integrations.models.ussd_configs import USSDProviderConfig


class AcceptedSecretsTests(SimpleTestCase):
    """Brilio's sandbox and live codes carry different secrets; both must be accepted."""

    def test_live_and_sandbox(self):
        cfg = USSDProviderConfig(callback_secret="live", sandbox_callback_secret="sbx")
        self.assertEqual(cfg.accepted_secrets(), ["live", "sbx"])

    def test_sandbox_only_optional(self):
        cfg = USSDProviderConfig(callback_secret="live")
        self.assertEqual(cfg.accepted_secrets(), ["live"])

    def test_none_set(self):
        self.assertEqual(USSDProviderConfig().accepted_secrets(), [])
