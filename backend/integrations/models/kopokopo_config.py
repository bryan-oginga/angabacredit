"""
A lender's Kopo Kopo account (Settings → Integrations → Kopo Kopo).

Kopo Kopo is an M-Pesa merchant provider: customers pay its till (or STK
prompt), and it can send money to phones, paybills and tills. Everything it
moves runs through the same M-Pesa tables and steps as Daraja
(finance.models.payment_provider), so this model only holds the account and
its credentials.

Callbacks come to /integrations/kopokopo/<schema>/<callback_token>/<kind>/:
the token picks this config and every request must carry Kopo Kopo's
X-KopoKopo-Signature (HMAC-SHA256 of the body, keyed with api_key).
"""
import uuid

from django.conf import settings
from django.db import connection, models
from encrypted_model_fields.fields import EncryptedCharField

from clients.models import Client

BASE_URLS = {
    "sandbox": "https://sandbox.kopokopo.com",
    "live": "https://api.kopokopo.com",
}


class TenantKopoKopoConfig(models.Model):
    class Environment(models.TextChoices):
        SANDBOX = "sandbox", "Sandbox (testing)"
        LIVE = "live", "Live"

    class AccountType(models.TextChoices):
        # Kopo Kopo (support, 9 Nov 2026): paybill payments come on the same
        # buygoods_transaction_received webhook, but `reference` then holds
        # the account the customer typed — not the M-Pesa receipt — so the
        # payment is keyed on Kopo Kopo's own transaction id instead.
        TILL = "till", "Till (Buy Goods)"
        PAYBILL = "paybill", "Paybill"

    tenant = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="kopokopo_config")
    environment = models.CharField(max_length=10, choices=Environment.choices, default=Environment.SANDBOX)

    # From app.kopokopo.com → Applications (sandbox.kopokopo.com for testing).
    client_id = EncryptedCharField(max_length=255)
    client_secret = EncryptedCharField(max_length=255)
    api_key = EncryptedCharField(max_length=255, help_text="Signs Kopo Kopo's webhooks to us")

    account_type = models.CharField(max_length=10, choices=AccountType.choices, default=AccountType.TILL)
    till_number = models.CharField(max_length=20, help_text="The till, or the paybill's till from Kopo Kopo")
    stk_till_number = models.CharField(
        max_length=20, blank=True, default="",
        help_text="Online Payments Account (K-number) for STK prompts — required for a paybill, which can't take prompts",
    )

    collections_enabled = models.BooleanField(default=True, help_text="Post till payments to loans")
    use_for_stk = models.BooleanField(default=False, help_text="Send repayment prompts through Kopo Kopo, not Daraja")
    payouts_enabled = models.BooleanField(default=False, help_text="Allow loan disbursements through Kopo Kopo")
    prefer_from_amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Disburse dialog picks Kopo Kopo from this amount up (its KSh 50 fee beats Safaricom's on big loans)",
    )
    is_active = models.BooleanField(default=True)

    callback_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    webhooks_registered_at = models.DateTimeField(null=True, blank=True)
    webhook_subscriptions = models.JSONField(default=dict, blank=True, help_text="event → Kopo Kopo subscription URL")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Kopo Kopo Config"
        verbose_name_plural = "Kopo Kopo Configs"
        unique_together = ("tenant",)

    def __str__(self):
        return f"{self.tenant.name} - Kopo Kopo till {self.till_number}"

    def save(self, *args, **kwargs):
        if not self.tenant_id:
            self.tenant = Client.objects.get(schema_name=connection.schema_name)
        super().save(*args, **kwargs)

    @classmethod
    def active(cls):
        return cls.objects.filter(is_active=True).first()

    @property
    def base_url(self) -> str:
        return BASE_URLS.get(self.environment, BASE_URLS["sandbox"])

    @property
    def is_paybill(self) -> bool:
        return self.account_type == self.AccountType.PAYBILL

    @property
    def stk_till(self) -> str:
        return self.stk_till_number or self.till_number

    def owns_till(self, till) -> bool:
        """True if a payload's till is one of ours. Kopo Kopo writes K-numbers with or without the K."""
        norm = lambda t: str(t or "").strip().upper().lstrip("K")
        return bool(till) and norm(till) in {norm(self.till_number), norm(self.stk_till_number)} - {""}

    def callback_url(self, kind: str) -> str:
        domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
        return f"https://{domain}/integrations/kopokopo/{self.tenant.schema_name}/{self.callback_token}/{kind}/"
