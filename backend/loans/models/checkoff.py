from decimal import Decimal

from django.db import models


class CheckoffRemittance(models.Model):
    """
    One payment from an employer covering its staff's installments for a
    month (loans.services.checkoff). Received on the paybill (it then came in
    as an unmatched payment, `suspense_item`), by bank or in cash, and split
    across the borrowers' loans (CheckoffAllocation).
    """

    class Channel(models.TextChoices):
        MPESA = "mpesa", "M-Pesa"
        BANK  = "bank",  "Bank"
        CASH  = "cash",  "Cash / cheque"

    employer     = models.ForeignKey("members.Employer", on_delete=models.PROTECT, related_name="remittances")
    period       = models.DateField(help_text="First day of the month the deductions are for.")
    amount       = models.DecimalField(max_digits=14, decimal_places=2)
    received_on  = models.DateField()
    channel      = models.CharField(max_length=10, choices=Channel.choices)
    reference    = models.CharField(max_length=64, blank=True, default="", help_text="M-Pesa receipt / bank reference.")
    suspense_item = models.OneToOneField("finance.SuspenseItem", on_delete=models.PROTECT, null=True, blank=True,
                                         related_name="checkoff_remittance")
    notes        = models.TextField(blank=True, default="")
    created_by   = models.CharField(max_length=150, blank=True, default="")
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period", "-received_on", "-id"]

    def __str__(self):
        return f"{self.employer.name} {self.period:%b %Y}: {self.amount}"

    @property
    def allocated(self):
        return sum((a.amount for a in self.allocations.all()), Decimal("0.00"))


class CheckoffAllocation(models.Model):
    remittance   = models.ForeignKey(CheckoffRemittance, on_delete=models.CASCADE, related_name="allocations")
    loan         = models.ForeignKey("loans.LoanApplication", on_delete=models.PROTECT, related_name="checkoff_allocations")
    amount       = models.DecimalField(max_digits=14, decimal_places=2)
    ledger_entry = models.OneToOneField("finance.GeneralLedger", on_delete=models.PROTECT, null=True, blank=True,
                                        related_name="checkoff_allocation")
    created_by   = models.CharField(max_length=150, blank=True, default="")
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
