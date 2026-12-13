from django.db import models
from django.utils import timezone
import uuid
from subscriptions.models.client_subscription import ClientSubscription

INVOICE_TYPE_CHOICES = [
    ('Regular', 'Regular'),
    ('Trial', 'Trial'),
]

STATUS_CHOICES = [
    ('Pending', 'Pending'),
    ('Paid', 'Paid'),
    ('Overdue', 'Overdue'),
]

PAYMENT_METHOD_CHOICES = [
    ('M-Pesa', 'M-Pesa'),
    ('Bank Transfer', 'Bank Transfer'),
    ('Credit Card', 'Credit Card'),
]


class Invoice(models.Model):
    client = models.ForeignKey('clients.Client', on_delete=models.CASCADE)
    invoice_description = models.CharField(max_length=255, blank=True, null=True)
    subscription = models.ForeignKey(ClientSubscription, on_delete=models.CASCADE)
    invoice_type = models.CharField(max_length=20, choices=INVOICE_TYPE_CHOICES, default='Subscription')
    invoice_number = models.CharField(max_length=20, unique=True, blank=True)
    amount_due = models.DecimalField(max_digits=10, decimal_places=2)
    # KES (Kenyan lenders, M-Pesa) or USD (everyone else, Paystack). Filled in
    # from the client when the invoice is created — see save().
    currency = models.CharField(max_length=3, default="", blank=True)
    billing_period_months = models.PositiveSmallIntegerField(
        default=1,
        help_text="How many billing-cycle months this invoice covers — drives how far "
                   "next_billing_date advances on confirmed payment (see billing.tasks.process_paystack_event).",
    )
    # The plan this invoice moves the subscription onto once paid (a plan
    # change from the Billing page, or a renewal after a scheduled downgrade).
    # Null = stay on the current plan. See billing.services.apply_invoice_payment.
    target_plan = models.ForeignKey(
        'subscriptions.SubscriptionPlan', on_delete=models.PROTECT, null=True, blank=True, related_name='+'
    )
    # Optional breakdown shown on the PDF and Billing page — e.g. the plan,
    # an onboarding fee and its discount: [{"description", "detail"?, "amount"}],
    # a discount as a negative amount. They add up to amount_due. Empty = the
    # invoice shows as one line, as before.
    line_items = models.JSONField(default=list, blank=True)
    # Money received so far. An invoice can be paid in parts (M-Pesa prompt or
    # paybill, any amount); it is marked paid once this reaches amount_due —
    # see billing.mpesa.settle_mpesa_payment.
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    issue_date = models.DateField(auto_now_add=True)
    due_date = models.DateField(null=True, blank=True)
    is_paid = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    payment_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(max_length=50, choices=PAYMENT_METHOD_CHOICES, null=True, blank=True)
    payment_reference = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['client', 'status']),
            models.Index(fields=['invoice_number']),
            models.Index(fields=['due_date']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['client', 'invoice_number'], name='unique_invoice_per_client'),
        ]

    # ----------------------------------------
    # Save Logic
    # ----------------------------------------
    def save(self, *args, **kwargs):
        # Generate invoice number if not already set
        if not self.invoice_number:
            self.invoice_number = f"INV-{uuid.uuid4().hex[:8].upper()}"
        if not self.currency:
            from billing.mpesa import billing_currency
            self.currency = billing_currency(self.client) if self.client_id else "KES"

        # Default issue_date/due_date only when not already set — issue_date
        # has auto_now_add=True so it's always None pre-save; defaulting
        # due_date unconditionally in this same branch used to clobber any
        # explicitly-passed due_date (e.g. generate_upcoming_invoices setting
        # due_date=subscription.next_billing_date) on every single creation.
        if not self.issue_date:
            self.issue_date = timezone.localdate()
        if not self.due_date:
            self.due_date = self.issue_date + timezone.timedelta(days=30)

        # Update status based on payment and due date
        today = timezone.localdate()
        if self.is_paid:
            self.status = 'Paid'
            if not self.payment_date:
                self.payment_date = today
        elif self.due_date and self.due_date < today:
            self.status = 'Overdue'
        else:
            self.status = 'Pending'

        super().save(*args, **kwargs)

    # ----------------------------------------
    # Helper Methods
    # ----------------------------------------

    @property
    def balance_due(self):
        """What's still owed: amount_due less any part payments (0 once paid)."""
        from decimal import Decimal
        if self.is_paid:
            return Decimal("0.00")
        return max(Decimal(self.amount_due or 0) - Decimal(self.amount_paid or 0), Decimal("0.00"))

    @property
    def is_part_paid(self):
        return not self.is_paid and (self.amount_paid or 0) > 0

    @property
    def is_overdue(self):
        """Check if the invoice is overdue."""
        if self.is_paid:
            return False
        return self.due_date and self.due_date < timezone.localdate()

    @property
    def days_until_due(self):
        """Calculate number of days until the due date."""
        if not self.due_date:
            return None
        delta = self.due_date - timezone.localdate()
        return delta.days

    def __str__(self):
        return f"Invoice #{self.invoice_number} for {self.client}"


