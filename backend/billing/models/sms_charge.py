from django.db import models


class SMSCharge(models.Model):
    """
    SMS units billed to a client on an invoice (see billing.sms_billing).
    Deleting an unpaid invoice deletes its charges, so the units simply become
    unbilled again and land on the next one.
    """
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, related_name="sms_charges")
    invoice = models.ForeignKey("invoicing.Invoice", on_delete=models.CASCADE, related_name="sms_charges")
    period = models.CharField(max_length=10, help_text="PlatformSMSUsage period (YYYY-MM).")
    units = models.PositiveIntegerField()
    rate = models.DecimalField(max_digits=6, decimal_places=2)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["period", "id"]

    def __str__(self):
        return f"{self.client_id} {self.period}: {self.units} x {self.rate}"
