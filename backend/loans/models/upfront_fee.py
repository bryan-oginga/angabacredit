from django.db import models

from .loan_application import LoanApplication


class UpfrontFeePayment(models.Model):
    """
    Money a client paid towards a loan's processing fee BEFORE the loan was
    disbursed — on products whose fee placement is "Processing fee paid before
    disbursement" (LoanProduct.FeePlacement.UPFRONT). See
    loans.services.upfront_fee.

    Held as owed to the client (Member Wallets & Overpayments, 2010) until the
    loan is disbursed; then the fee part becomes Fee Income and anything paid
    above the fee goes to the loan as a repayment. A loan that's rejected keeps
    its payments here, still held, for staff to refund or move.
    """

    class Source(models.TextChoices):
        PAYBILL  = "paybill",  "Paybill (matched automatically)"
        MANUAL   = "manual",   "Recorded by staff"
        SUSPENSE = "suspense", "From Unmatched payments"

    loan = models.ForeignKey(LoanApplication, on_delete=models.PROTECT, related_name="upfront_fee_payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    receipt = models.CharField(max_length=64, blank=True, help_text="M-Pesa receipt / payment reference")
    method = models.CharField(max_length=10, default="MPESA", help_text="MPESA / BANK / CASH")
    received_at = models.DateTimeField()
    source = models.CharField(max_length=10, choices=Source.choices)
    c2b_transaction = models.OneToOneField("finance.MpesaC2BTransaction", on_delete=models.PROTECT,
                                           null=True, blank=True, related_name="upfront_fee_payment")
    suspense_item = models.OneToOneField("finance.SuspenseItem", on_delete=models.PROTECT,
                                         null=True, blank=True, related_name="upfront_fee_payment")
    recorded_by = models.CharField(max_length=150, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True, help_text="When the loan was disbursed and this was booked")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["received_at", "id"]

    def __str__(self):
        return f"{self.loan.application_ref}: {self.amount} ({self.receipt or self.source})"
