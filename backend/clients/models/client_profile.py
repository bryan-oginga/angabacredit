import os

from django.db import models
from django.utils import timezone
from colorfield.fields import ColorField
import logging
from clients.models.client import Client  
from django.db import connection
import uuid
import os
from django.core.validators import FileExtensionValidator
from lendpoint.storage_paths import tenant_prefixed_path

logger = logging.getLogger(__name__)



def upload_path(instance, filename):
    # Prefer the client's own schema_name over connection.schema_name — the
    # connection may be in the wrong schema context (e.g. during admin saves).
    try:
        schema = instance.client.schema_name or connection.schema_name
    except (AttributeError, Exception):
        schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "clients", unique_name)



class ClientProfile(models.Model):
    
    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name='profile')
    
    # Contact information
    location = models.CharField(max_length=255, blank=True, null=True)
    website = models.URLField(blank=True, null=True)

    # Branding
    logo = models.ImageField(upload_to=upload_path, null=True, blank=True, validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png'])]   )
    brand_color = ColorField(max_length=27, default="#042C22", format="hexa", null=True, blank=True)
    secondary_color = ColorField(max_length=27, default="#69b662", format="hexa", null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class  Meta:
        managed = True
        verbose_name = 'Profile'
        verbose_name_plural = 'Profile'

    def __str__(self):
        return f"Profile for {self.client.organization_name}"


