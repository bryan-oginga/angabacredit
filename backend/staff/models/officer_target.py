from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class OfficerTarget(models.Model):
    """
    A loan officer's own monthly targets, set by an admin. Effective from
    `month` until a later row replaces it, so a target set once carries
    forward without being re-entered every month, and past months keep the
    target that applied then (staff.services.collection_performance).

    collection_target is the main measure (the officer's score is collected
    ÷ this). Blank = no personal collection target: the officer takes an
    equal share of whatever the organisation target leaves after the
    personal ones. new_clients_target (first-time borrowers) is tracked
    beside it but doesn't feed the score.
    """

    officer = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.CASCADE, related_name="officer_targets",
    )
    month = models.DateField(help_text="First month this applies to (always the 1st).")
    collection_target = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    new_clients_target = models.PositiveIntegerField(null=True, blank=True)
    set_by = models.ForeignKey(
        "tenant_accounts.TenantUser", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["officer_id", "-month"]
        constraints = [
            models.UniqueConstraint(fields=["officer", "month"], name="unique_officer_target_month"),
        ]

    def save(self, *args, **kwargs):
        if self.month:
            self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.officer_id} from {self.month:%b %Y}: {self.collection_target}"
