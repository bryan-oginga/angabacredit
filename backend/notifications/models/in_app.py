from django.db import models
from django.utils import timezone


class InAppNotification(models.Model):

    class EventType(models.TextChoices):
        # Tenant events
        LOAN_APPLIED        = "loan_applied",        "Loan Application"
        LOAN_APPROVED       = "loan_approved",        "Loan Approved"
        LOAN_DISBURSED      = "loan_disbursed",       "Loan Disbursed"
        LOAN_REPAYMENT      = "loan_repayment",       "Loan Repayment"
        LOAN_OVERDUE        = "loan_overdue",         "Loan Overdue"
        MEMBER_REGISTERED   = "member_registered",    "Client Registered"
        SAVINGS_DEPOSIT     = "savings_deposit",      "Savings Deposit"
        COMMISSION_EARNED   = "commission_earned",    "Commission Earned"
        # Admin events (public schema)
        TENANT_CREATED      = "tenant_created",       "New Tenant"
        TENANT_PROVISIONED  = "tenant_provisioned",   "Tenant Provisioned"
        TENANT_FAILED       = "tenant_failed",        "Tenant Setup Failed"
        PAYMENT_RECEIVED    = "payment_received",     "Payment Received"
        INVOICE_GENERATED   = "invoice_generated",    "Invoice Generated"
        # System
        SYSTEM_ALERT        = "system_alert",         "System Alert"

    class Priority(models.TextChoices):
        LOW    = "low",    "Low"
        NORMAL = "normal", "Normal"
        HIGH   = "high",   "High"

    # Who receives it — nullable so system-wide notifications don't need a user
    user_id     = models.IntegerField(db_index=True, null=True, blank=True)

    event_type  = models.CharField(
        max_length=50,
        choices=EventType.choices,
        db_index=True
    )
    priority    = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.NORMAL
    )

    title       = models.CharField(max_length=255)
    message     = models.TextField()

    # Deep-link data — e.g. {"loan_id": 42, "member_id": 7}
    data        = models.JSONField(null=True, blank=True)

    is_read     = models.BooleanField(default=False, db_index=True)
    read_at     = models.DateTimeField(null=True, blank=True)

    # Soft-dismiss ("Clear") — kept in the DB for audit/reporting, just
    # excluded from the default inbox list once dismissed.
    is_dismissed   = models.BooleanField(default=False, db_index=True)
    dismissed_at   = models.DateTimeField(null=True, blank=True)

    created_at  = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "in_app_notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user_id", "is_read", "created_at"]),
            models.Index(fields=["event_type", "created_at"]),
        ]

    def __str__(self):
        return f"[{self.event_type}] {self.title}"

    def mark_read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=["is_read", "read_at"])

    def dismiss(self):
        if not self.is_dismissed:
            self.is_dismissed = True
            self.dismissed_at = timezone.now()
            self.save(update_fields=["is_dismissed", "dismissed_at"])