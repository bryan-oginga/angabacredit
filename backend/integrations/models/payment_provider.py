from django.db import models, transaction

from integrations.payment_providers import ACCOUNT_TYPES, CUSTOM_NAME_PROVIDERS, PAYMENT_PROVIDERS


class PaymentProvider(models.Model):
    """
    A mobile money (or bank) account the lender collects repayments on, from
    the catalogue in integrations/payment_providers.py: MTN MoMo, Airtel
    Money, Orange Money, Wave, EcoCash… The primary one is quoted in client
    reminder SMS and emails instead of the M-Pesa paybill.

    Payment instructions only — no API connection — so repayments on it are
    recorded by staff or uploaded from a statement.
    """

    provider = models.CharField(max_length=40, choices=[(k, p["name"]) for k, p in PAYMENT_PROVIDERS.items()])
    # Only for "Other mobile money" / "Bank account": the name clients know it by.
    display_name = models.CharField(max_length=80, blank=True, default="")
    account_type = models.CharField(max_length=20, choices=list(ACCOUNT_TYPES.items()), default="merchant")
    account_number = models.CharField(max_length=60)
    account_name = models.CharField(max_length=120, blank=True, default="",
                                    help_text="Name the payer sees, e.g. the registered business name.")
    is_primary = models.BooleanField(default=False, help_text="Quoted in client payment reminders.")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_primary", "created_at"]

    def __str__(self):
        return self.instructions()

    @property
    def name(self):
        if self.provider in CUSTOM_NAME_PROVIDERS and self.display_name:
            return self.display_name
        return PAYMENT_PROVIDERS.get(self.provider, {}).get("name", self.provider)

    def instructions(self):
        """'MTN MoMo merchant code 123456 (Jomoaa Ltd)'"""
        text = f"{self.name} {ACCOUNT_TYPES.get(self.account_type, '')} {self.account_number}".replace("  ", " ")
        return f"{text} ({self.account_name})" if self.account_name else text

    def save(self, *args, **kwargs):
        with transaction.atomic():
            # One primary at a time; the first one added becomes primary.
            if self.is_primary:
                PaymentProvider.objects.exclude(pk=self.pk).filter(is_primary=True).update(is_primary=False)
            elif not PaymentProvider.objects.exclude(pk=self.pk).filter(is_primary=True).exists():
                self.is_primary = True
            super().save(*args, **kwargs)

    @classmethod
    def primary(cls):
        return cls.objects.filter(is_primary=True, is_active=True).first()
