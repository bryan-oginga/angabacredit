from django.db import models
import uuid



class TenantMpesaURLRegistration(models.Model):
    RESPONSE_TYPES = [
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    short_code = models.CharField(max_length=10, unique=True)
    response_type = models.CharField(max_length=20, choices=RESPONSE_TYPES, default='Completed')
    confirmation_url = models.URLField()
    validation_url = models.URLField()
    
    # M-Pesa response details
    originator_conversation_id = models.CharField(max_length=50, null=True, blank=True)
    response_code = models.CharField(max_length=10, null=True, blank=True)
    response_description = models.TextField(null=True, blank=True)
    
    is_registered = models.BooleanField(default=False)
    registered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'mpesa_url_registrations'
    
    def __str__(self):
        return f"URL Registration - {self.short_code}"
    
    class Meta:
        verbose_name = 'Registered URL'
        verbose_name_plural = 'Registered URL'
   

    
