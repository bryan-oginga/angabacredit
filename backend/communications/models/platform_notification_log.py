from django.conf import settings
from django.db import models


class PlatformNotificationLog(models.Model):
    """
    Delivery log for platform → tenant sends (system-triggered and manual).

    Lives in the public schema. This is deliberately separate from
    notifications.NotificationLog, which lives in TENANT_APPS and is only
    migrated into per-tenant schemas — writing there from a public-schema
    context (which is where every "shared"-scope dispatch runs: reactivation,
    suspension, trial expiry, billing reminders, etc.) fails silently because
    the table doesn't exist in the public schema at all.
    """

    STATUS_CHOICES = [
        ("sent", "Sent"),
        ("failed", "Failed"),
        ("skipped", "Skipped"),
    ]
    CHANNEL_CHOICES = [
        ("email", "Email"),
        ("sms", "SMS"),
    ]

    event = models.CharField(max_length=64, db_index=True)
    client = models.ForeignKey(
        "clients.Client", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="platform_notification_logs",
    )
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, db_index=True)

    recipient_email = models.EmailField(null=True, blank=True)
    recipient_phone = models.CharField(max_length=20, null=True, blank=True)
    error = models.TextField(null=True, blank=True)

    # Set only for admin-initiated manual/campaign sends — null for
    # system-triggered ones (trial expiry, auto-suspend, etc).
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    metadata = models.JSONField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["event", "created_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.event} → {self.client_id} [{self.status}]"
