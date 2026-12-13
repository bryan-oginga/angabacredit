from django.db import models


class MpesaBillingPayment(models.Model):
    """
    One M-Pesa payment received for LendPoint billing on the platform paybill,
    keyed by its M-Pesa receipt (TransID). A paybill that takes STK push also
    fires a C2B confirmation for the same payment, in either order — the
    unique receipt is what stops it being applied twice.
    """

    SOURCE_STK = "STK"
    SOURCE_C2B = "C2B"
    SOURCE_CHOICES = [(SOURCE_STK, "STK prompt"), (SOURCE_C2B, "Paybill")]

    APPLIED = "APPLIED"
    UNMATCHED = "UNMATCHED"    # account number matches no client
    PART_PAID = "PART_PAID"    # less than the invoice balance: counted toward it, invoice stays open
    UNDERPAID = "UNDERPAID"    # legacy (before part payments): less than the invoice, reconciled by hand
    NO_INVOICE = "NO_INVOICE"  # client found, but nothing to apply it to
    STATUS_CHOICES = [
        (APPLIED, "Applied"),
        (PART_PAID, "Part payment"),
        (UNMATCHED, "Unmatched account"),
        (UNDERPAID, "Underpaid"),
        (NO_INVOICE, "No open invoice"),
    ]

    receipt = models.CharField(max_length=50, unique=True)
    source = models.CharField(max_length=5, choices=SOURCE_CHOICES)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES)
    client = models.ForeignKey(
        "clients.Client", on_delete=models.SET_NULL, null=True, blank=True, related_name="mpesa_billing_payments"
    )
    invoice = models.ForeignKey(
        "invoicing.Invoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="mpesa_payments"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    account_reference = models.CharField(max_length=100, blank=True)
    msisdn = models.CharField(max_length=100, blank=True)
    payer_name = models.CharField(max_length=150, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "M-Pesa billing payment"

    def __str__(self):
        return f"{self.receipt} {self.amount} {self.status}"
