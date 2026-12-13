from django.conf import settings
import ipaddress

from django.db import models, connection
from encrypted_model_fields.fields import EncryptedCharField
from clients.models import Client

class USSDProviderConfig(models.Model):
    """
    A tenant's USSD gateway connection. Each provider has its own
    credentials and callback URL (auto-generated in save()):

    - Africa's Talking — AT calls us; we hold their API username + key.
    - Brilio Technologies (Intouch VAS relay) — Brilio forwards each request
      with the per-code callback secret from the Brilio portal in an
      `Authentication` header; no API username/key involved.
    - Other — any gateway that speaks the same JSON contract as Brilio
      (sessionId/msisdn/text in, text/responseType out) and sends the
      callback secret the same way. `provider_name` holds its real name.

    `allowed_ips` optionally pins callbacks to the gateway's addresses, on
    top of whatever credential the provider uses.
    """

    class Provider(models.TextChoices):
        BRILIO          = "brilio",         "Brilio Technologies"
        AFRICAS_TALKING = "africastalking", "Africa's Talking"
        OTHER           = "other",          "Other provider"

    # Providers that call the JSON endpoint and authenticate with callback_secret
    SECRET_PROVIDERS = (Provider.BRILIO, Provider.OTHER)

    tenant = models.OneToOneField(
        Client,
        on_delete=models.CASCADE,
        related_name="ussd_config",
        help_text="The client/business owning this configuration."
    )
    
    provider = models.CharField(
        max_length=20,
        choices=Provider.choices,
        default=Provider.AFRICAS_TALKING,
        help_text="Which USSD gateway relays sessions to us.",
    )

    # Display label — kept in sync with `provider` in save(); free text for OTHER
    provider_name = models.CharField(
        max_length=100, 
        default="Africa's Talking",
        help_text="Name of the gateway provider."
    )
    ussd_code = models.CharField(
        max_length=20, 
        help_text="The code assigned to this business (e.g., *384*123#)."
    )

    # Africa's Talking credentials (unused for Brilio)
    api_username = models.CharField(
        max_length=100,
        blank=True,
        help_text="The username from the Africa's Talking dashboard."
    )
    api_key = EncryptedCharField(
        max_length=500,
        blank=True,
        help_text="The production API key (will be encrypted)."
    )

    # Brilio / other-provider credential (unused for Africa's Talking)
    callback_secret = EncryptedCharField(
        max_length=500,
        blank=True,
        help_text="Shared secret the gateway sends in the Authentication header.",
    )
    # Optional second secret, accepted alongside callback_secret. Brilio gives
    # its developer-portal sandbox code a different secret from the live
    # bulk-portal menu, so both can hit the same callback URL without swapping.
    sandbox_callback_secret = EncryptedCharField(
        max_length=500,
        blank=True,
        help_text="Optional sandbox/test secret, also accepted in the Authentication header.",
    )

    allowed_ips = models.JSONField(
        default=list,
        blank=True,
        help_text="IPs / CIDR ranges allowed to call the callback URL. Empty = any.",
    )

    is_live = models.BooleanField(
        default=True,
        help_text="Toggle to activate live or sand box ."
    )

    # Status Control
    is_active = models.BooleanField(
        default=True,
        help_text="Toggle to enable or disable USSD service for this tenant."
    )

    # Technical fields (Hidden/Automated)
    callback_url = models.URLField(
        max_length=500,
        editable=False,
        help_text="Auto-generated URL for Africa's Talking callback."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "USSD Business Config"
        verbose_name_plural = "USSD Business Configs"

    def __str__(self):
        return f"{self.tenant.name} - {self.ussd_code}"


    def save(self, *args, **kwargs):
        if not hasattr(self, 'tenant') or not self.tenant:
            self.tenant = Client.objects.get(schema_name=connection.schema_name)

        schema_slug = self.tenant.schema_name
        base_domain = settings.MPESA_CALLBACK_DOMAIN

        if self.provider != self.Provider.OTHER or not (self.provider_name or "").strip():
            self.provider_name = self.Provider(self.provider).label
        if self.provider == self.Provider.BRILIO:
            self.callback_url = f"https://{base_domain}/integrations/ussd/intouch/session/{schema_slug}/"
        elif self.provider == self.Provider.OTHER:
            self.callback_url = f"https://{base_domain}/integrations/ussd/gateway/session/{schema_slug}/"
        else:
            self.callback_url = f"https://{base_domain}/integrations/ussd/session/{schema_slug}/"

        super().save(*args, **kwargs)

    def ip_allowed(self, ip: str | None) -> bool:
        """True when no allowlist is set, or `ip` falls inside one of its entries."""
        if not self.allowed_ips:
            return True
        if not ip:
            return False

    def accepted_secrets(self) -> list[str]:
        """Secrets a JSON-gateway callback may present (live first, then sandbox)."""
        return [s for s in (self.callback_secret, self.sandbox_callback_secret) if s]
        try:
            addr = ipaddress.ip_address(ip.strip())
        except ValueError:
            return False

    def accepted_secrets(self) -> list[str]:
        """Secrets a JSON-gateway callback may present (live first, then sandbox)."""
        return [s for s in (self.callback_secret, self.sandbox_callback_secret) if s]
        for entry in self.allowed_ips:
            try:
                if addr in ipaddress.ip_network(str(entry).strip(), strict=False):
                    return True
            except ValueError:
                continue
        return False

    def accepted_secrets(self) -> list[str]:
        """Secrets a JSON-gateway callback may present (live first, then sandbox)."""
        return [s for s in (self.callback_secret, self.sandbox_callback_secret) if s]
