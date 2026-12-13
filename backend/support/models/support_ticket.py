import uuid
from django.db import models
from django.conf import settings


class SupportTicket(models.Model):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    class Category(models.TextChoices):
        GENERAL = "general", "General"
        TECHNICAL = "technical", "Technical"
        BILLING = "billing", "Billing"
        FEATURE = "feature", "Feature Request"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PENDING = "pending", "Pending"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket_number = models.CharField(max_length=20, unique=True, editable=False)

    # Who submitted it
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_tickets",
    )
    name = models.CharField(max_length=150)
    email = models.EmailField()

    # Ticket details
    subject = models.CharField(max_length=255)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.GENERAL)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)

    # Slack notification tracking
    slack_notified = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "support_tickets"
        ordering = ["-created_at"]
        verbose_name = "Support Ticket"
        verbose_name_plural = "Support Tickets"

    def __str__(self):
        return f"{self.ticket_number} — {self.subject}"

    def save(self, *args, **kwargs):
        # Auto-generate ticket number like TKT-00042
        if not self.ticket_number:
            last = SupportTicket.objects.order_by("created_at").last()
            next_num = (last.ticket_number_int + 1) if last else 1
            self.ticket_number = f"TKT-{next_num:05d}"
        super().save(*args, **kwargs)

    @property
    def ticket_number_int(self):
        """Extract the numeric part of the ticket number for sequencing."""
        try:
            return int(self.ticket_number.split("-")[1])
        except (IndexError, ValueError):
            return 0