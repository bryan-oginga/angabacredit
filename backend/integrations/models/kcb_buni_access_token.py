from django.db import models


class TenantKcbBuniAccessToken(models.Model):
    token = models.TextField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'tenant_kcb_buni_access_tokens'
        ordering = ['-created_at']
        verbose_name = 'KCB Buni Access Token'
        verbose_name_plural = 'KCB Buni Access Tokens'

    def __str__(self):
        return f"KCB Buni Access Token - {self.created_at}"
