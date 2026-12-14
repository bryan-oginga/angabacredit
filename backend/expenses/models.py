import os
import uuid

from django.db import models, connection

from lendpoint.storage_paths import tenant_prefixed_path


def expense_receipt_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "expense_receipts", unique_name)


class ExpenseCategory(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

class Expense(models.Model):
    category = models.ForeignKey(ExpenseCategory, on_delete=models.CASCADE, related_name='expenses')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True, null=True)
    incurred_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    receipt = models.FileField(upload_to=expense_receipt_upload_path, blank=True, null=True)
    approved = models.BooleanField(default=False)
    recorded_by = models.CharField(max_length=150, null=True, blank=True)
    approved_by = models.CharField(max_length=150, null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    # Null = head-office / not branch-specific (and every expense on a plan
    # without 'multi_branch'). Defaults to the recorder's branch on create.
    branch = models.ForeignKey(
        "branch.Branch", on_delete=models.SET_NULL, null=True, blank=True, related_name="expenses",
    )

    class Meta:
        ordering = ['-incurred_on', '-created_at']

    def __str__(self):
        return f"{self.category.name} - {self.amount} on {self.incurred_on}"

class IncomeCategory(models.Model):
    """
    A kind of income that isn't from lending — insurance commission, loan
    brokerage fees, truck sales commission… Each gets its own income account
    in the books (created on first use), so it's its own line on the P&L.
    """
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    account = models.ForeignKey("finance.Account", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+", help_text="Income account in the books (set on first use)")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OtherIncome(models.Model):
    """
    Money received from outside lending. Recorded once, posted to the books
    straight away (no approval step): Dr where it landed / Cr the category's
    income account. See expenses.services.other_income.
    """

    class ReceivedInto(models.TextChoices):
        MPESA = "MPESA", "MTN Mobile Money"
        AIRTEL = "AIRTEL", "Airtel Money"
        BANK = "BANK", "Bank"
        CASH = "CASH", "Cash"

    category = models.ForeignKey(IncomeCategory, on_delete=models.PROTECT, related_name="incomes")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    received_on = models.DateField()
    received_into = models.CharField(max_length=10, choices=ReceivedInto.choices, default=ReceivedInto.MPESA)
    reference = models.CharField(max_length=100, blank=True, default="", help_text="M-Pesa code / bank reference")
    description = models.TextField(blank=True, default="")
    recorded_by = models.CharField(max_length=150, blank=True, default="")
    branch = models.ForeignKey("branch.Branch", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Set when the income came from a client — e.g. a registration fee
    # (members.services.registration_fee).
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, null=True, blank=True,
                               related_name="other_incomes")
    # The paybill payment / unmatched payment it came from, so it's never counted twice.
    c2b_transaction = models.OneToOneField("finance.MpesaC2BTransaction", on_delete=models.PROTECT,
                                           null=True, blank=True, related_name="other_income")
    suspense_item = models.OneToOneField("finance.SuspenseItem", on_delete=models.PROTECT,
                                         null=True, blank=True, related_name="other_income")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-received_on", "-created_at"]

    def __str__(self):
        return f"{self.category.name} - {self.amount} on {self.received_on}"
