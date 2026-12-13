from django.db import models

class TenantMpesaAccessToken(models.Model):
    token = models.TextField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'tenant_access_tokens'
        ordering = ['-created_at']
        verbose_name = 'Access Token'
        verbose_name_plural = 'Access Tokens'
    
    def __str__(self):
        return f"Access Token - {self.created_at}"
    
