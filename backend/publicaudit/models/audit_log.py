import uuid
from django.db import models
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth import get_user_model

User = get_user_model()


class PublicAuditLog(models.Model):
    """
    Audit log for PUBLIC schema events:
    - Authentication (login/logout/fail)
    - Tenant resolution
    - Anonymous access
    - Security & system events
    """

    CATEGORY_CHOICES = [
        ("access", "Access"),
        ("security", "Security"),
        ("auth", "Authentication"),
        ("tenant", "Tenant Resolution"),
        ("admin", "Admin"),
        ("system", "System"),
    ]

    ACTION_CHOICES = [
        ("view", "View"),
        ("login", "Login"),
        ("logout", "Logout"),
        ("login_failed", "Login Failed"),
        ("resolve", "Tenant Resolved"),
        ("resolve_failed", "Tenant Resolve Failed"),
        ("rate_limit", "Rate Limited"),
        ("blocked", "Blocked"),
        ("error", "Error"),
        # ── Admin/tenant-lifecycle actions (super-admin portal) ─────────
        ("create", "Create"),
        ("update", "Update"),
        ("delete", "Delete"),
        ("suspend", "Suspend"),
        ("reactivate", "Reactivate"),
        ("archive", "Archive"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES)
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)

    # User is OPTIONAL and often unavailable in public requests
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="public_audit_logs",
        help_text="Authenticated user if known (often null)",
    )

    # Optional generic reference (e.g. Tenant, Domain, User)
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    object_id = models.UUIDField(null=True, blank=True)
    content_object = GenericForeignKey("content_type", "object_id")

    # Request context
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    session_key = models.CharField(max_length=64, null=True, blank=True)

    # Structured extra data
    metadata = models.JSONField(null=True, blank=True)

    # Timestamp
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        db_table = "public_audit_log"
        indexes = [
            models.Index(fields=["category", "action"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["user"]),
        ]

    def __str__(self):
        return f"[PUBLIC] {self.category}:{self.action} @ {self.created_at}"
