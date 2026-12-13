from django.core.validators import MinValueValidator
from decimal import Decimal
from django.db import models


class MonthlyCollectionTarget(models.Model):
    """
    Organization-wide repayment collection target for a single calendar
    month, set by a business_admin. Individual loan officer targets are not
    stored — they're computed dynamically by splitting this amount evenly
    across every currently-active loan_officer (see
    staff.services.collection_performance.get_individual_target), so the
    split always reflects today's actual headcount rather than a stale
    snapshot from when the target was first set.
    """

    month = models.DateField(
        unique=True,
        help_text="Always normalized to the 1st of the target month.",
    )
    target_amount = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    set_by = models.ForeignKey(
        "tenant_accounts.TenantUser",
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-month"]
        verbose_name = "Monthly Collection Target"
        verbose_name_plural = "Monthly Collection Targets"

    def save(self, *args, **kwargs):
        if self.month:
            self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.month:%B %Y} target: {self.target_amount}"
