from django.db import models, connection, transaction
from encrypted_model_fields.fields import EncryptedCharField
from clients.models import Client


class TenantMpesaConfig(models.Model):
    """
    One Daraja paybill or Buy Goods till. A tenant can have several (e.g. separate paybills for
    two business lines); each has its own Daraja app and credentials.

    - Incoming C2B payments are matched to a paybill by the BusinessShortCode
      in Safaricom's callback (for_shortcode). Every paybill registers the same
      per-tenant confirmation URL — Safaricom allows that — so adding a
      paybill never touches an existing paybill's registration.
    - A till (account_type="till") collects only: `till_number` is what
      customers pay to, `shortcode` is the store/head-office number the
      Daraja app is linked to (often the same). Till payments carry no
      account number, so the callback matches them by the payer's phone.
      Tills can't send money (B2C) — disbursements use a paybill
      (for_disbursement()).
    - Outgoing calls (STK prompts, B2C disbursements) and the paybill number
      quoted in SMS reminders use the primary paybill (primary()).
    """
    # Tenant auto-set using schema_name
    tenant = models.ForeignKey(
        Client, on_delete=models.CASCADE, related_name="mpesa_config"
    )

    label = models.CharField(
        max_length=60, blank=True, default="",
        help_text="Name staff see for this paybill, e.g. 'Loans' or 'Savings'",
    )
    is_primary = models.BooleanField(
        default=False,
        help_text="Used for STK prompts, disbursements and the paybill number in SMS reminders",
    )

    PAYBILL = "paybill"
    TILL = "till"
    ACCOUNT_TYPES = [(PAYBILL, "Paybill"), (TILL, "Till (Buy Goods)")]
    account_type = models.CharField(max_length=10, choices=ACCOUNT_TYPES, default=PAYBILL)
    till_number = models.CharField(
        max_length=20, blank=True, default="",
        help_text="Buy Goods till customers pay to (tills only)",
    )

    # C2B & B2C credentials. For a till: the store / head-office number.
    shortcode = models.CharField(max_length=20)
    passkey = EncryptedCharField(max_length=255,null=True, blank=True)
    consumer_key = EncryptedCharField(max_length=255)
    consumer_secret = EncryptedCharField(max_length=255)

    # Endpoints
    base_url = models.URLField(default="https://api.safaricom.co.ke")
    access_token_url = models.URLField(
        default="https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"
    )
    c2b_register_url = models.URLField(
        default="https://api.safaricom.co.ke/mpesa/c2b/v2/registerurl",
        blank=True,
        null=True,
    )
    b2c_payment_url = models.URLField(
        default="https://api.safaricom.co.ke/mpesa/b2c/v3/paymentrequest"
    )

    # STK credentials
    stk_push_url    = models.URLField(
        default="https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest"
    )

    stk_passkey = EncryptedCharField(
        max_length=255,
        help_text="Lipa Na M-Pesa Online passkey from Safaricom portal"
    )

    # B2C — no defaults on purpose. 'testapi'/'Safaricom123!!' are Safaricom's
    # public sandbox credentials; defaulting to them let an incomplete tenant
    # onboarding silently ship with public, attacker-known B2C credentials
    # instead of failing loudly.
    # Required for paybills (the serializer enforces it); tills have no B2C.
    initiator_name = models.CharField(max_length=255, blank=True, default="")
    initiator_password = EncryptedCharField(max_length=255, blank=True, default="")
    security_credential = EncryptedCharField(max_length=500, null=True, blank=True)

    # Auto-generated URLs (no need to enter in front-end)
    b2c_callback_url = models.URLField(blank=True)
    b2c_timeout_url = models.URLField(blank=True)
    c2b_confirmation_url = models.URLField(blank=True, null=True)
    c2b_validation_url = models.URLField(blank=True, null=True)
    stk_callback_url = models.URLField(blank=True, null=True)


    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "M-Pesa Config"
        verbose_name_plural = "M-Pesa Configs"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "shortcode"], name="uniq_tenant_mpesa_shortcode"),
        ]
        # Primary first, so any leftover .first() still gets the primary.
        ordering = ["-is_primary", "created_at"]


    def __str__(self):
        name = f" ({self.label})" if self.label else ""
        return f"{self.tenant.name} - {self.pay_number}{name} M-Pesa Config"

    @property
    def is_till(self):
        return self.account_type == self.TILL

    @property
    def pay_number(self):
        """The number customers pay to: the till for a till, else the paybill."""
        return (self.till_number or self.shortcode) if self.is_till else self.shortcode

    @classmethod
    def primary(cls):
        """The paybill for outgoing calls and SMS reminders, or None."""
        return cls.objects.order_by("-is_primary", "created_at").first()

    @classmethod
    def for_disbursement(cls):
        """The config B2C disbursements go out of: the primary if it's a
        paybill, else the oldest paybill. None when there are only tills."""
        return cls.objects.filter(account_type=cls.PAYBILL).order_by("-is_primary", "created_at").first()

    @classmethod
    def for_shortcode(cls, shortcode):
        """The paybill/till a C2B callback's BusinessShortCode belongs to, or
        None. Buy Goods callbacks may carry the store number or the till."""
        if not shortcode:
            return None
        code = str(shortcode).strip()
        return (
            cls.objects.filter(shortcode=code).first()
            or cls.objects.filter(account_type=cls.TILL, till_number=code).first()
        )

    def save(self, *args, **kwargs):
        if not self.tenant_id:
            self.tenant = Client.objects.get(schema_name=connection.schema_name)

        others = TenantMpesaConfig.objects.exclude(pk=self.pk)
        # The first paybill is the primary; a new primary demotes the old one.
        if not self.is_primary and not others.filter(is_primary=True).exists():
            self.is_primary = True

        # Where Safaricom sends callbacks. Production default; local testing
        # points it at a tunnel (MPESA_CALLBACK_DOMAIN=xyz.trycloudflare.com).
        from django.conf import settings
        base_api_domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
        slug = self.tenant.schema_name
        # Newer tenants carry a random token after their name so the URLs
        # can't be guessed from it (older tenants keep their registered URLs).
        if self.tenant.mpesa_callback_token:
            slug = f"{slug}/{self.tenant.mpesa_callback_token}"

        self.b2c_callback_url = f"https://{base_api_domain}/integrations/b2c/result/{slug}/"
        self.b2c_timeout_url = f"https://{base_api_domain}/integrations/b2c/timeout/{slug}/"
        self.c2b_confirmation_url = f"https://{base_api_domain}/integrations/c2b/confirmation/{slug}/"
        self.c2b_validation_url = f"https://{base_api_domain}/integrations/c2b/validation/{slug}/"
        self.stk_callback_url = f"https://{base_api_domain}/integrations/stk/callback/{slug}/"
        with transaction.atomic():
            if self.is_primary:
                others.filter(is_primary=True).update(is_primary=False)
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        was_primary = self.is_primary
        with transaction.atomic():
            result = super().delete(*args, **kwargs)
            # Hand primary to the oldest remaining paybill.
            if was_primary:
                nxt = TenantMpesaConfig.objects.order_by("created_at").first()
                if nxt:
                    TenantMpesaConfig.objects.filter(pk=nxt.pk).update(is_primary=True)
        return result


 