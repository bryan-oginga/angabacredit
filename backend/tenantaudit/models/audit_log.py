import uuid
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.conf import settings

User = get_user_model()


class TenantAuditLog(models.Model):
   
    CATEGORY_CHOICES = [
        ("access", "Access"),
        ("security", "Security"),
        ("member", "Member"),
        ("loan", "Loan"),
        ("staff", "Staff"),
        ("admin", "Admin"),
        ("system", "System"),
    ]

    ACTION_CHOICES = [
        ("view", "View"),
        ("create", "Create"),
        ("update", "Update"),
        ("delete", "Delete"),
        ("login", "Login"),
        ("logout", "Logout"),
        ("approve", "Approve"),
        ("reject", "Reject"),
        ("disburse", "Disburse"),
        ("activate", "Activate"),
        ("deactivate", "Deactivate"),
        ("rollover", "Rollover"),
        ("flag_review", "Flag for Review"),
        ("password_reset", "Password Reset"),
        ("disable", "Disable"),
        ("enable", "Enable"),
        ("export", "Export"),
        ("rate_limit", "Rate Limited"),
        ("lock", "Account Locked"),
        ("permission_denied", "Permission Denied"),
    ]

 
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES)
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,  # ✅ resolves to tenant schema User after migration
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )

    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True,blank=True,)
    object_id = models.UUIDField(null=True, blank=True)
    content_object = GenericForeignKey("content_type", "object_id")

 
    # Request context
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    session_key = models.CharField(max_length=64, null=True, blank=True)

    # Extra structured data
    metadata = models.JSONField(null=True, blank=True)

    # Time
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "action"]),
            models.Index(fields=["user"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"[{self.created_at}] {self.category}:{self.action} by {self.user or 'Anonymous'}"
