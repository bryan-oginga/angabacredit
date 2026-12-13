from django.db import models
from clients.models import Client
from encrypted_model_fields.fields import EncryptedCharField


class SMSConfig(models.Model):
    """
    Per-tenant SMS provider configuration.

    Stored in each tenant's own schema (integrations is a TENANT_APP).
    The tenant FK is kept for explicit tracking and admin queries.
    """
    tenant = models.OneToOneField(
        Client, on_delete=models.CASCADE, related_name="sms_config"
    )
    provider_name = models.CharField(max_length=100)
    api_endpoint  = models.URLField()
    api_key       = EncryptedCharField(max_length=255)
    username      = models.CharField(max_length=255)
    sender_id     = models.CharField(max_length=50)
    callback_url  = models.URLField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "SMS Config"
        verbose_name_plural = "SMS Configs"

    def __str__(self):
        return f"{self.tenant.schema_name} — {self.provider_name} ({self.sender_id})"
