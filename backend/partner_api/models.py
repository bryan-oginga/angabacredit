import hashlib
import hmac
import secrets
import uuid

from django.db import models
from django.utils import timezone
from encrypted_model_fields.fields import EncryptedCharField

KEY_PREFIX = "lp_live_"


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


class ApiKey(models.Model):
    """
    A secret a lender's own system uses to call /api/v1/partner/. Only the
    SHA-256 hash is stored; the full key is shown once, at creation.

    A key acts on behalf of the business admin who created it — if that
    admin is deactivated or stops being an admin, the key stops working.
    """
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=16, unique=True, db_index=True)
    key_hash = models.CharField(max_length=64)
    scopes = models.JSONField(default=list)
    # Empty = any IP. Otherwise only these addresses may use the key.
    allowed_ips = models.JSONField(default=list, blank=True)
    rate_limit_per_minute = models.PositiveIntegerField(default=120)

    created_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, related_name="api_keys",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_used_ip = models.GenericIPAddressField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.prefix})"

    @classmethod
    def generate(cls, **fields):
        """Create a key. Returns (api_key, raw_key) — raw_key is never stored."""
        prefix = secrets.token_hex(4)
        raw_key = f"{KEY_PREFIX}{prefix}_{secrets.token_urlsafe(32)}"
        api_key = cls.objects.create(prefix=prefix, key_hash=hash_key(raw_key), **fields)
        return api_key, raw_key

    @classmethod
    def find(cls, raw_key: str):
        """The key matching raw_key, or None. Doesn't check revocation/expiry."""
        if not raw_key.startswith(KEY_PREFIX):
            return None
        prefix = raw_key[len(KEY_PREFIX):].split("_", 1)[0]
        key = cls.objects.select_related("created_by__user").filter(prefix=prefix).first()
        if key is None or not hmac.compare_digest(key.key_hash, hash_key(raw_key)):
            return None
        return key

    @property
    def status(self):
        if self.revoked_at:
            return "revoked"
        if self.expires_at and self.expires_at <= timezone.now():
            return "expired"
        return "active"

    def has_scope(self, scope):
        return scope in (self.scopes or [])


class ApiRequestLog(models.Model):
    """One row per partner API call, including rejected ones."""
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, null=True, blank=True, related_name="requests")
    # The prefix presented, kept for calls whose key didn't match (bad/revoked keys).
    key_prefix = models.CharField(max_length=16, blank=True, default="")
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=255)
    status_code = models.PositiveSmallIntegerField()
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["api_key", "-created_at"])]


class WebhookEndpoint(models.Model):
    """A URL on the lender's side that LendPoint POSTs events to."""
    # Consecutive failed deliveries before the endpoint is switched off.
    MAX_CONSECUTIVE_FAILURES = 50

    url = models.URLField(max_length=500)
    description = models.CharField(max_length=150, blank=True, default="")
    secret = EncryptedCharField(max_length=128)
    events = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    disabled_reason = models.CharField(max_length=255, blank=True, default="")

    created_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.url

    @staticmethod
    def new_secret():
        return "whsec_" + secrets.token_urlsafe(32)


class WebhookDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    # Wait before each retry; one attempt more than this list is the cap.
    RETRY_DELAYS = [60, 300, 1800, 7200, 21600]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries")
    event = models.CharField(max_length=50, db_index=True)
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    response_code = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.TextField(blank=True, default="")
    error = models.CharField(max_length=255, blank=True, default="")
    next_retry_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class PartnerSms(models.Model):
    """One row per POST /sms/ that passed validation, whether or not it went out."""
    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        REFUSED = "refused", "Not sent"   # SMS off, units used up, no SMS setup

    api_key = models.ForeignKey(ApiKey, on_delete=models.SET_NULL, null=True, related_name="sms")
    phone = models.CharField(max_length=20, db_index=True)
    # Masked (digits and codes hidden): these are often sign-in codes.
    preview = models.CharField(max_length=200, blank=True, default="")
    length = models.PositiveSmallIntegerField(default=0)
    units = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices)
    error = models.CharField(max_length=255, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
