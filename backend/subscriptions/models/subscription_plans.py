from django.db import models
from django.utils import timezone
import uuid

class SubscriptionPlan(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    yearly_price = models.DecimalField(max_digits=10, decimal_places=2)
    monthly_price = models.DecimalField(max_digits=10, decimal_places=2)
    # What lenders outside Kenya pay (billed in USD through Paystack). Empty =
    # converted from the KES price at billing.mpesa.KES_PER_USD.
    monthly_price_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    yearly_price_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    billing_cycle = models.CharField(max_length=20, choices=[('monthly','Monthly'),('yearly','Yearly')])
    is_trial = models.BooleanField(default=False)
    duration_days = models.PositiveIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    

    class Meta:
        db_table = ''
        managed = True
        verbose_name = 'Plan'
        verbose_name_plural = 'Plans'

    def price_in(self, currency, cycle="monthly"):
        """This plan's monthly or yearly price in KES or USD."""
        kes = self.yearly_price if cycle == "yearly" else self.monthly_price
        if currency != "USD":
            return kes
        usd = self.yearly_price_usd if cycle == "yearly" else self.monthly_price_usd
        if usd is not None:
            return usd
        from billing.mpesa import kes_to_usd
        return kes_to_usd(kes)

    def save(self, *args, **kwargs):
        # Trial plans keep their custom duration_days (e.g. 14 days)
        if not self.is_trial:
            if self.billing_cycle == 'monthly':
                self.duration_days = 30
            elif self.billing_cycle == 'yearly':
                self.duration_days = 365
        super().save(*args, **kwargs)


