from django.db import models, connection
from encrypted_model_fields.fields import EncryptedCharField
from clients.models import Client


class TenantKcbBuniConfig(models.Model):
    # Tenant auto-set using schema_name
    tenant = models.ForeignKey(
        Client, on_delete=models.CASCADE, related_name="kcb_buni_config"
    )

    # OAuth2 client-credentials — issued when you register an Application
    # on the Buni developer portal and generate keys for it.
    consumer_key = EncryptedCharField(max_length=255)
    consumer_secret = EncryptedCharField(max_length=255)

    # https://sandbox.buni.kcbgroup.com for UAT/testing. Swap to the
    # production base URL once KCB issues production credentials — Buni
    # does not appear to share a sandbox/production host like Safaricom does.
    base_url = models.URLField(default="https://uat.buni.kcbgroup.com")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "KCB Buni Config"
        verbose_name_plural = "KCB Buni Configs"
        unique_together = ("tenant",)
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.tenant.name} - KCB Buni Config"

    def save(self, *args, **kwargs):
        if not self.tenant_id:
            self.tenant = Client.objects.get(schema_name=connection.schema_name)
        super().save(*args, **kwargs)
