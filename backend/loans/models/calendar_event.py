from django.db import models


class CalendarEvent(models.Model):
    """
    A staff-added entry on the loan calendar (field visit, meeting, follow-up).
    Loan events — disbursements, due installments, maturities, payments — are
    derived from loan data, not stored here.
    """

    title = models.CharField(max_length=200)
    date = models.DateField(db_index=True)
    time = models.TimeField(null=True, blank=True, help_text="Blank = all-day.")
    notes = models.TextField(blank=True, default="")
    # Optional links, so an event can show on the right officer's / branch's view.
    loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.CASCADE, null=True, blank=True, related_name="calendar_events",
    )
    branch = models.ForeignKey(
        "branch.Branch", on_delete=models.SET_NULL, null=True, blank=True, related_name="calendar_events",
    )
    created_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="calendar_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "time"]

    def __str__(self):
        return f"{self.date} — {self.title}"
