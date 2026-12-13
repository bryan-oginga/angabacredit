from django.db import models


class ReferralEarning(models.Model):
    """
    One row per rewarded referral. Created once — when the referred
    Client's first invoice is marked paid — by refferal.signals. Never
    created for signups that haven't converted to a paying subscription
    yet (those just show up as "pending" in the stats view, computed live
    from Client.referrals_made).
    """

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        WITHDRAWAL_REQUESTED = "withdrawal_requested", "Withdrawal Requested"
        PAID_OUT = "paid_out", "Paid Out"

    referrer = models.ForeignKey(
        "clients.Client", on_delete=models.CASCADE, related_name="referral_earnings"
    )
    referred_client = models.OneToOneField(
        "clients.Client", on_delete=models.CASCADE, related_name="referral_earning"
    )
    invoice = models.ForeignKey(
        "invoicing.Invoice", on_delete=models.SET_NULL, null=True, blank=True
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.AVAILABLE)

    created_at = models.DateTimeField(auto_now_add=True)
    withdrawal_requested_at = models.DateTimeField(null=True, blank=True)
    paid_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.amount} to {self.referrer.organization_name} for referring {self.referred_client.organization_name}"
