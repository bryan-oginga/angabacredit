import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TrustedDevice(models.Model):
    """
    A phone a client proved they hold (SMS code to their registered number),
    so their 4-digit app PIN works on it — and only on it. The app keeps the
    raw token in SecureStore; only its SHA-256 is stored here.

    Public schema, like GlobalUser: the mobile app signs in before it knows
    which institution (schema) the client belongs to. See
    accounts.services.pin_login_service.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trusted_devices")
    tenant_schema = models.CharField(max_length=63)
    token_hash = models.CharField(max_length=64, unique=True)
    label = models.CharField(max_length=120, blank=True, default="", help_text="e.g. 'Samsung SM-A155F (android)'")
    # Set when the phone was just proved by SMS (or by a password sign-in):
    # a new PIN may be set on it until then. Covers first PIN and forgot PIN.
    may_set_pin_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "revoked_at"])]

    def __str__(self):
        return f"{self.label or 'Device'} — user {self.user_id} ({self.tenant_schema})"

    @classmethod
    def issue(cls, user, *, label="", pin_window_minutes=15):
        """A new trusted device for `user`; returns (device, raw_token)."""
        raw = secrets.token_urlsafe(32)
        device = cls.objects.create(
            user=user,
            tenant_schema=user.tenant_schema,
            token_hash=_hash(raw),
            label=(label or "")[:120],
            may_set_pin_until=timezone.now() + timezone.timedelta(minutes=pin_window_minutes),
        )
        return device, raw

    @classmethod
    def lookup(cls, raw_token):
        """The live device for this token, or None."""
        if not raw_token:
            return None
        return (cls.objects.select_related("user")
                .filter(token_hash=_hash(str(raw_token)), revoked_at__isnull=True).first())

    @property
    def may_set_pin(self):
        return bool(self.may_set_pin_until and timezone.now() < self.may_set_pin_until)

    def revoke(self):
        self.revoked_at = timezone.now()
        self.save(update_fields=["revoked_at"])

    @classmethod
    def revoke_all_for(cls, user):
        cls.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())
