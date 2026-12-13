from decimal import Decimal

from django.db import models
from django.utils import timezone
from subscriptions.models.subscription_plans import SubscriptionPlan

class ClientSubscription(models.Model):
  
    client = models.OneToOneField(
        'clients.Client',
        on_delete=models.CASCADE,
        related_name='subscription'
    )

    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT)

    start_date = models.DateField()
    end_date = models.DateField()
    next_billing_date = models.DateField()

    subscription_status = models.CharField(
        max_length=20,
        choices=[('active','Active'),('expired','Expired'),('cancelled','Cancelled')],
        default='active'
    )

    is_trial = models.BooleanField(default=False)
    is_cancelled = models.BooleanField(default=False)

    # A downgrade the tenant chose on the Billing page: the current plan runs
    # to the end of the period already paid for, then switches on
    # pending_plan_date (billing.tasks.apply_scheduled_plan_changes). Renewal
    # invoices are priced on pending_plan meanwhile — see renewal_plan.
    pending_plan = models.ForeignKey(
        SubscriptionPlan, on_delete=models.PROTECT, null=True, blank=True, related_name='+'
    )
    pending_plan_date = models.DateField(null=True, blank=True)

    # ── Agreed discount (set from the admin portal, client page) ──────────
    # A negotiated monthly price for THIS client on its CURRENT plan, e.g.
    # 4,000 instead of Professional's 5,000. While on, every bill, reminder,
    # payment amount and billing screen uses it; switched off (or past
    # discount_ends_on) everything goes back to the plan price. Tied to
    # discount_plan: moving to another plan drops it automatically.
    discount_enabled = models.BooleanField(default=False)
    discount_monthly_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    discount_plan = models.ForeignKey(
        SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    discount_ends_on = models.DateField(
        null=True, blank=True, help_text="Optional: the discount stops applying after this date."
    )
    discount_note = models.CharField(max_length=255, blank=True, default="")

    @property
    def renewal_plan(self):
        """The plan the next renewal is billed on."""
        return self.pending_plan or self.plan

    # ── Pricing (the one place a client's price is worked out) ────────────

    def discount_applies_to(self, plan, on_date=None):
        """Is the agreed discount in force for `plan` right now?"""
        on_date = on_date or timezone.localdate()
        return bool(
            self.discount_enabled
            and self.discount_monthly_price is not None
            and plan is not None
            and self.discount_plan_id == plan.pk
            and (self.discount_ends_on is None or on_date <= self.discount_ends_on)
        )

    @property
    def discount_active(self):
        return self.discount_applies_to(self.plan)

    @property
    def currency(self):
        """KES for Kenyan lenders (M-Pesa), USD for everyone else (Paystack).
        An agreed discount price is in this currency too."""
        if not hasattr(self, "_currency"):
            from billing.mpesa import billing_currency
            self._currency = billing_currency(self.client)
        return self._currency

    def monthly_price_for(self, plan=None):
        """What this client pays a month on `plan` (default: current plan), in self.currency."""
        plan = plan or self.plan
        if self.discount_applies_to(plan):
            return self.discount_monthly_price
        return plan.price_in(self.currency, "monthly")

    def yearly_price_for(self, plan=None):
        plan = plan or self.plan
        if self.discount_applies_to(plan):
            return self.discount_monthly_price * 12
        return plan.price_in(self.currency, "yearly")

    def cycle_amount(self, plan=None):
        """One billing cycle on `plan`: a year for yearly plans, else a month."""
        plan = plan or self.plan
        return self.yearly_price_for(plan) if plan.billing_cycle == "yearly" else self.monthly_price_for(plan)

    def has_expired(self):
        return timezone.now().date() > self.end_date

    @property
    def is_active(self):
        return not self.has_expired() and not self.is_cancelled

    def save(self, *args, **kwargs):
        if not self.end_date and self.plan and self.start_date:
            self.end_date = self.start_date + timezone.timedelta(days=self.plan.duration_days)
        
        # Set status based on current state
        if self.is_cancelled:
            self.subscription_status = 'cancelled'
        elif self.has_expired():
            self.subscription_status = 'expired'
        elif not self.subscription_status:
            self.subscription_status = 'active'
            
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.client} - {self.plan.name}"
    
    
