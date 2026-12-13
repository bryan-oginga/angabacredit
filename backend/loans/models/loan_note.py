from django.db import models
from django.utils import timezone

from members.models import Member

from .loan_application import LoanApplication


class LoanNote(models.Model):
    """
    A dated staff note on a client, usually about one of their loans — a call,
    a visit, a promise to pay. Migrated lenders bring their old system's loan
    comments here; staff keep adding to them after cutover.
    """

    class ContactMethod(models.TextChoices):
        CALL       = "call",       "Phone call"
        SMS        = "sms",        "SMS"
        EMAIL      = "email",      "Email"
        HOME_VISIT = "home_visit", "Home visit"
        WORK_VISIT = "work_visit", "Work visit"
        OFFICE     = "office",     "At the office"
        OTHER      = "other",      "Other"

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="notes")
    loan   = models.ForeignKey(
        LoanApplication, on_delete=models.CASCADE, related_name="notes", null=True, blank=True,
        help_text="Blank for a note about the client in general.",
    )
    text = models.TextField()

    author      = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    # Kept as text so imported notes show who wrote them in the old system.
    author_name = models.CharField(max_length=150, blank=True, default="")

    # Collections follow-up (all optional).
    contact_method = models.CharField(max_length=20, choices=ContactMethod.choices, blank=True, default="")
    contacted_on   = models.DateField(null=True, blank=True)
    responded      = models.BooleanField(null=True, blank=True)
    promise_date   = models.DateField(null=True, blank=True)
    promise_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    imported_from = models.CharField(max_length=30, blank=True, default="")
    # Not auto_now_add: imported notes keep the date they were written.
    created_at    = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["member", "created_at"]), models.Index(fields=["loan", "created_at"])]

    def __str__(self):
        return f"Note on {self.loan.application_ref if self.loan_id else self.member} ({self.created_at:%Y-%m-%d})"
