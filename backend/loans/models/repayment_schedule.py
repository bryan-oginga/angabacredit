# loans/models/repayment_schedule.py
from decimal import Decimal, ROUND_HALF_UP

from django.db import models

from settings.utils import tenant_localdate

from .loan_application import LoanApplication


class LoanRepaymentSchedule(models.Model):

    # Our own schedules only have installments. Migrated schedules also carry
    # the source system's standalone rows: a fee charged on the release date
    # (no principal/interest), a penalty it charged (penalty_amount only) and
    # an early-settlement payoff.
    class RowType(models.TextChoices):
        INSTALLMENT = "installment", "Installment"
        FEE         = "fee",         "Fee"
        PENALTY     = "penalty",     "Penalty"
        SETTLEMENT  = "settlement",  "Settlement"

    loan = models.ForeignKey(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name="repayment_schedule",
    )

    installment_number = models.PositiveIntegerField()
    due_date           = models.DateField()

    # ── Money fields — 2dp to match LoanApplication ───────────────────────────
    amount_due     = models.DecimalField(max_digits=14, decimal_places=2)
    penalty_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    amount_paid    = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    paid_on = models.DateField(null=True, blank=True)
    is_paid = models.BooleanField(default=False)

    # How amount_due splits into principal / interest / fees — filled in by
    # the accounting service the first time it posts for this loan (blank on
    # tenants without double-entry accounting enabled, and never used there).
    principal_due = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    interest_due  = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    fee_due       = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    row_type    = models.CharField(max_length=12, choices=RowType.choices, default=RowType.INSTALLMENT)
    description = models.CharField(max_length=255, blank=True, default="")
    # Penalty rows charged by a product PenaltyRule: which rule, and a key
    # (rule / installment / occurrence) so the daily run never charges twice.
    penalty_rule = models.ForeignKey("loans.PenaltyRule", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    penalty_key  = models.CharField(max_length=100, blank=True, default="")

    # Set once each reminder type actually goes out for this installment.
    # due_date never changes on an existing row, so "due N days before" (N is
    # the tenant's own configured days_before_due) and "due today" can each
    # only be true on one calendar day in this row's life — a timestamp is
    # enough to make RepaymentReminderService idempotent against beat
    # misfires / manual re-triggers without needing a date match.
    reminder_advance_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_today_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together     = ("loan", "installment_number")
        constraints = [
            models.UniqueConstraint(fields=["loan", "penalty_key"], condition=~models.Q(penalty_key=""),
                                    name="schedule_unique_penalty_key"),
        ]
        ordering            = ["due_date"]
        verbose_name        = "Loan Schedule"
        verbose_name_plural = "Loan Schedules"

    def __str__(self):
        return f"{self.loan.application_ref} — Installment {self.installment_number}"

    # ── Decimal helper ─────────────────────────────────────────────────────────

    @staticmethod
    def _d(value) -> Decimal:
        """Coerce to Decimal rounded to 2dp. Uses str() to avoid float precision issues."""
        if value is None:
            return Decimal("0.00")
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # ── Derived properties (read-only) ─────────────────────────────────────────

    @property
    def total_due(self) -> Decimal:
        """Amount due + any penalty."""
        return self._d(self.amount_due + (self.penalty_amount or Decimal("0.00")))

    @property
    def balance_remaining(self) -> Decimal:
        """How much is still owed on this installment."""
        return self._d(self.total_due - (self.amount_paid or Decimal("0.00")))

    @property
    def is_overdue(self) -> bool:
        """True if unpaid and past due date."""
        # tenant_localdate(), not timezone.now().date() — due_date is a plain
        # DateField set to the tenant's local calendar day, but .date() on a
        # UTC-aware "now" returns the UTC day, which lags the tenant's local
        # day by up to a few hours for any tenant east of UTC. That falsely
        # delayed is_overdue (and the 5% penalty gated on it) near midnight.
        return not self.is_paid and tenant_localdate() > self.due_date

    # ── Penalty ────────────────────────────────────────────────────────────────

    def apply_penalty(self, rate=Decimal("5.00"), kind="percent") -> Decimal:
        """
        Apply a one-time penalty if overdue and not yet penalised: `rate`% of
        the installment, or a flat `rate` when kind == "flat". PenaltyService
        passes the organisation's Settings → Financial values.
        Returns the penalty amount applied (or 0.00 if skipped).
        """
        if self.is_paid or not self.is_overdue:
            return Decimal("0.00")

        if self.penalty_amount > Decimal("0.00"):
            return Decimal("0.00")  # already penalised

        rate = Decimal(str(rate or 0))
        penalty = self._d(rate if kind == "flat" else self.amount_due * rate / Decimal("100"))
        if penalty <= Decimal("0.00"):
            return Decimal("0.00")
        self.penalty_amount = penalty
        self.save(update_fields=["penalty_amount"])
        return penalty

    # ── Payment ────────────────────────────────────────────────────────────────

    def apply_payment(self, amount: Decimal, payment_date=None) -> Decimal:
        """
        Allocate a payment to this installment.

        Returns the amount actually consumed — may be less than `amount`
        if the installment is nearly fully paid (excess goes to next installment).

        Caller is responsible for:
          - Passing amount as Decimal (not float)
          - Calling loan.recalculate_outstanding_balance() after all
            installments for this payment have been processed
          - Calling loan.update_completion_status() to close the loan if needed
        """
        amount = self._d(amount)

        if amount <= Decimal("0.00") or self.is_paid:
            return Decimal("0.00")

        remaining = self.balance_remaining
        applied   = min(amount, remaining)

        self.amount_paid = self._d(self.amount_paid + applied)

        if self.amount_paid >= self.total_due:
            self.amount_paid = self.total_due  # clamp — no overshoot on the row
            self.is_paid     = True
            self.paid_on     = payment_date or tenant_localdate()

        self.save(update_fields=["amount_paid", "is_paid", "paid_on"])
        return applied