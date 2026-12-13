# audit/models/base.py
import uuid
from django.db import models
from django.utils import timezone

class AuditBaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        abstract = True
