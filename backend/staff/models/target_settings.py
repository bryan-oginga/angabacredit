from django.db import models


class TargetSettings(models.Model):
    """
    How this organisation sets collection targets (one row per tenant, pk=1).

    FIXED      — an admin types the amounts: one org-wide monthly target shared
                 across loan officers, and/or each officer's own target.
    PORTFOLIO  — nobody types an amount: an officer's target for the month is
                 what falls due that month on the loans assigned to them
                 (instalments = principal + interest + fees, plus penalties).
                 Balances cleared by a rollover (an offset) don't count.
                 See staff.services.collection_performance.
    """

    class Method(models.TextChoices):
        FIXED = "fixed", "Fixed amount"
        PORTFOLIO = "portfolio", "Loan portfolio"

    target_method = models.CharField(max_length=20, choices=Method.choices, default=Method.FIXED)
    updated_by = models.ForeignKey(
        "tenant_accounts.TenantUser", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Target Settings"
        verbose_name_plural = "Target Settings"

    @classmethod
    def current_method(cls) -> str:
        row = cls.objects.filter(pk=1).only("target_method").first()
        return row.target_method if row else cls.Method.FIXED

    def __str__(self):
        return f"Targets: {self.get_target_method_display()}"
