"""
Bulk SMS: staff compose one message and send it to a filtered list of
clients (all, due, overdue, inactive, never applied, a group, hand-picked…).

The recipient list and each personalised message are frozen into
BulkSMSRecipient rows when staff press Send, so what goes out is exactly
what the confirm screen showed — the background task only delivers them.
"""
from django.db import models
from django.utils import timezone


class SMSTemplate(models.Model):
    """A saved message staff can reuse in the bulk SMS composer."""

    class Kind(models.TextChoices):
        SERVICE     = "service",     "Service / reminder"
        PROMOTIONAL = "promotional", "Promotional"

    name       = models.CharField(max_length=100)
    body       = models.TextField()
    kind       = models.CharField(max_length=12, choices=Kind.choices, default=Kind.SERVICE)
    created_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "sms_templates"
        ordering = ["name"]

    def __str__(self):
        return self.name


class BulkSMSCampaign(models.Model):
    """One bulk send: the message, who it was for, and how it went."""

    class Kind(models.TextChoices):
        SERVICE     = "service",     "Service / reminder"
        # Promotional sends skip clients who opted out of promotions.
        PROMOTIONAL = "promotional", "Promotional"

    class Status(models.TextChoices):
        QUEUED    = "queued",    "Queued"
        SENDING   = "sending",   "Sending"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    message        = models.TextField(help_text="As typed, with {placeholders}.")
    kind           = models.CharField(max_length=12, choices=Kind.choices, default=Kind.SERVICE)
    audience       = models.CharField(max_length=30)
    audience_label = models.CharField(max_length=200, blank=True, default="")
    filters        = models.JSONField(default=dict, blank=True)
    status         = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED,
                                      db_index=True)

    total_recipients = models.PositiveIntegerField(default=0)
    sent_count       = models.PositiveIntegerField(default=0)
    failed_count     = models.PositiveIntegerField(default=0)
    skipped_count    = models.PositiveIntegerField(default=0, help_text="No valid phone, duplicate or opted out.")
    total_parts      = models.PositiveIntegerField(default=0, help_text="SMS segments across all recipients.")

    created_by   = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name="+")
    created_at   = models.DateTimeField(default=timezone.now, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "bulk_sms_campaigns"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Bulk SMS #{self.pk} → {self.audience_label or self.audience}"

    def refresh_counts(self):
        """Recount from the recipient rows; mark completed once none are left to send."""
        counts = dict(self.recipients.values_list("status").annotate(n=models.Count("id")))
        self.sent_count = counts.get(BulkSMSRecipient.Status.SENT, 0)
        self.failed_count = counts.get(BulkSMSRecipient.Status.FAILED, 0)
        fields = ["sent_count", "failed_count"]
        left = counts.get(BulkSMSRecipient.Status.PENDING, 0) + counts.get(BulkSMSRecipient.Status.SENDING, 0)
        if not left and self.status in (self.Status.QUEUED, self.Status.SENDING):
            self.status = self.Status.COMPLETED
            self.completed_at = timezone.now()
            fields += ["status", "completed_at"]
        self.save(update_fields=fields)


class BulkSMSRecipient(models.Model):

    class Status(models.TextChoices):
        PENDING   = "pending",   "Pending"
        SENDING   = "sending",   "Sending"
        SENT      = "sent",      "Sent"
        FAILED    = "failed",    "Failed"
        CANCELLED = "cancelled", "Cancelled"

    campaign = models.ForeignKey(BulkSMSCampaign, on_delete=models.CASCADE, related_name="recipients")
    member   = models.ForeignKey("members.Member", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    name     = models.CharField(max_length=255, blank=True, default="")
    phone    = models.CharField(max_length=20)
    text     = models.TextField(help_text="The personalised message actually sent.")
    parts    = models.PositiveSmallIntegerField(default=1)
    status   = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    error    = models.CharField(max_length=300, blank=True, default="")
    sent_at  = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "bulk_sms_recipients"
        indexes = [models.Index(fields=["campaign", "status"])]

    def __str__(self):
        return f"{self.phone} ({self.status})"
