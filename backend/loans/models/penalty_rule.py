from django.db import models

from .loan_product import LoanProduct


class PenaltyRule(models.Model):
    """
    A product's penalty setting (loans.services.penalty_rules applies them).

    Products with no active rule keep the original behaviour: a one-time 5%
    of each overdue installment after the organisation's grace period
    (PenaltyService). Once a product has a rule, only its rules apply.

    Like Loandisk, settings of the same kind never add up: on any date the
    rule in force is the one with the latest `applies_from` that has started.
    """

    class Kind(models.TextChoices):
        LATE           = "late",           "Late installment"
        AFTER_MATURITY = "after_maturity", "After maturity"

    class Basis(models.TextChoices):
        INSTALLMENT_P     = "installment_p",     "% of the overdue installment's principal"
        INSTALLMENT_PI    = "installment_pi",    "% of the overdue installment's principal + interest"
        INSTALLMENT_TOTAL = "installment_total", "% of the overdue installment (incl. fees)"
        OVERDUE_P         = "overdue_p",         "% of all unpaid principal"
        OVERDUE_PI        = "overdue_pi",        "% of all unpaid principal + interest"
        OVERDUE_TOTAL     = "overdue_total",     "% of all unpaid principal + interest + fees"
        FIXED             = "fixed",             "Fixed amount"

    class Frequency(models.TextChoices):
        ONCE    = "once",    "Once"
        DAILY   = "daily",   "Every day"
        WEEKLY  = "weekly",  "Every week"
        MONTHLY = "monthly", "Every month"

    product = models.ForeignKey(LoanProduct, on_delete=models.CASCADE, related_name="penalty_rules")
    name    = models.CharField(max_length=100)
    kind    = models.CharField(max_length=20, choices=Kind.choices, default=Kind.LATE)
    basis   = models.CharField(max_length=20, choices=Basis.choices, default=Basis.INSTALLMENT_PI)
    rate    = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True, help_text="% of the basis.")
    amount  = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                  help_text="For a fixed penalty.")
    grace_days = models.PositiveIntegerField(default=0, help_text="Days after the due date / maturity before it starts.")
    # Grace missed: charge the grace days too, as if there had been no grace.
    # Paid within the grace: nothing is charged either way.
    backdate_grace = models.BooleanField(
        default=False, help_text="If still unpaid after the grace days, count penalties from the due date.")
    frequency  = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.ONCE)
    max_times  = models.PositiveIntegerField(null=True, blank=True,
                                             help_text="Stop after this many charges (recurring only; blank = no limit).")
    cap_percent = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True,
                                      help_text="Stop once the loan's penalties reach this % of principal + interest + fees.")
    cap_amount  = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                      help_text="Stop once the loan's penalties reach this amount (e.g. 3000).")
    applies_from = models.DateField(null=True, blank=True, help_text="Blank = from the loan's start.")
    is_active    = models.BooleanField(default=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product", "kind", "applies_from", "id"]

    def __str__(self):
        return f"{self.product.name}: {self.name}"

    def describe(self):
        what = (f"{self.amount:,.2f}" if self.basis == self.Basis.FIXED
                else f"{self.rate:g}% of {self.get_basis_display().split(' of ', 1)[-1]}")
        when = f"{self.grace_days} day(s) after {'maturity' if self.kind == self.Kind.AFTER_MATURITY else 'the due date'}"
        if self.backdate_grace and self.grace_days:
            when += ", then counted back from that date (grace days included)"
        often = "" if self.frequency == self.Frequency.ONCE else f", then {self.get_frequency_display().lower()}"
        return f"{what}, {when}{often}"
