from django.db import models


class TenantFeatures(models.Model):
    """
    Per-tenant feature flags and terminology labels.
    Singleton per tenant (always pk=1). Populated from the plan preset
    when the tenant is provisioned; individual flags can be overridden
    by a superadmin via the features API.

    features  — maps feature_key → bool (True = enabled)
    labels    — maps label_key → display string (terminology per plan)

    Default empty dicts: fail-open (frontend shows everything) until
    the preset service writes the correct values.
    """

    features = models.JSONField(default=dict, blank=True)
    labels = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Tenant Features"
        verbose_name_plural = "Tenant Features"

    def __str__(self):
        return "Tenant Features"

    @classmethod
    def for_tenant(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def is_enabled(self, feature_key: str) -> bool:
        """Returns True if the feature is enabled, True if key is missing (fail-open)."""
        return bool(self.features.get(feature_key, True))

    def get_label(self, key: str, default: str = "") -> str:
        return self.labels.get(key, default)
