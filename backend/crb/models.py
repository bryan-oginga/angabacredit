"""
Credit reference bureau checks — one shape for every bureau.

CRBConnection  the lender's own subscription at one bureau (Metropol,
               TransUnion, Creditinfo). What the credentials are differs per
               bureau, so they're an encrypted JSON blob checked against the
               provider's field list (crb.providers) — adding a bureau needs
               no migration. Same design as banking.BankConnection.
CreditCheck    one look-up of one client: who asked, with the client's
               consent, what the bureau said (score, grade, listing, accounts),
               and the bureau's raw answer kept for the loan file. A check can
               also be recorded by hand from a report the lender pulled on the
               bureau's own portal.
"""
import json

from django.db import models
from encrypted_model_fields.fields import EncryptedTextField


class CRBConnection(models.Model):
    provider = models.CharField(max_length=30, unique=True,
                                help_text="Key in crb.providers.registry, e.g. 'metropol'")
    label = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False, help_text="Bureau used when staff don't pick one")
    credentials_json = EncryptedTextField(default="{}")

    created_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "provider"]

    def __str__(self):
        return self.display_name

    @property
    def provider_class(self):
        from crb.providers.registry import get_provider_class
        return get_provider_class(self.provider)

    def client(self):
        return self.provider_class(self)

    @property
    def display_name(self):
        cls = self.provider_class
        return self.label or (cls.name if cls else self.provider)

    @property
    def credentials(self) -> dict:
        try:
            return json.loads(self.credentials_json or "{}")
        except (TypeError, ValueError):
            return {}

    @credentials.setter
    def credentials(self, value: dict):
        self.credentials_json = json.dumps(value or {})


class CreditCheck(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Requested"
        SUCCESS = "success", "Report received"
        NOT_FOUND = "not_found", "No record at the bureau"
        FAILED = "failed", "Failed"

    class Source(models.TextChoices):
        API = "api", "Bureau API"
        MANUAL = "manual", "Recorded by staff"

    class Listing(models.TextChoices):
        POSITIVE = "positive", "Positive"
        NEGATIVE = "negative", "Negative (adverse listing)"
        UNKNOWN = "", "Not stated"

    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="credit_checks")
    loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True, related_name="credit_checks",
    )
    connection = models.ForeignKey(CRBConnection, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="checks")
    provider = models.CharField(max_length=30, help_text="Bureau key, kept if the connection is removed")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.API)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)

    identity_type = models.CharField(max_length=20, default="national_id")
    identity_number = models.CharField(max_length=30)

    score = models.IntegerField(null=True, blank=True)
    grade = models.CharField(max_length=20, blank=True)
    listing = models.CharField(max_length=10, choices=Listing.choices, blank=True, default="")
    open_accounts = models.IntegerField(null=True, blank=True)
    non_performing_accounts = models.IntegerField(null=True, blank=True)
    total_outstanding = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    total_arrears = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    bureau_reference = models.CharField(max_length=100, blank=True)
    summary = models.TextField(blank=True, help_text="Plain-language result shown to the approver")
    error = models.TextField(blank=True)
    raw_response = models.JSONField(default=dict, blank=True)

    consent_confirmed = models.BooleanField(default=False,
                                            help_text="Staff confirmed the client consented to the check")
    note = models.TextField(blank=True)
    requested_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["member", "provider", "status"])]

    def __str__(self):
        return f"{self.provider} {self.identity_number} ({self.status})"

    @property
    def provider_name(self):
        from crb.providers.registry import get_provider_class
        cls = get_provider_class(self.provider)
        return cls.short_name if cls else self.provider
