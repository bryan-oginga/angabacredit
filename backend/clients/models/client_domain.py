from django_tenants.models import  DomainMixin
from django.db import models
import logging

logger = logging.getLogger(__name__)


# Keep existing Domain and PublicMemberIndex as they are
class Domain(DomainMixin):
    is_primary = models.BooleanField(default=True)
    ssl_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Domain'
        verbose_name_plural = 'Domains'
        ordering = ['-is_primary', 'domain']

    def __str__(self):
        return f"{self.domain}{' (Primary)' if self.is_primary else ''}"


