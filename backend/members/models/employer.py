from django.db import models


class Employer(models.Model):
    """
    A borrower's employer, for payslip loans repaid by check-off: the
    employer deducts installments from salaries and sends one remittance a
    month (loans.CheckoffRemittance). `code` is what they type as the account
    number when paying the lender's paybill.
    """
    name          = models.CharField(max_length=200)
    code          = models.CharField(max_length=30, unique=True,
                                     help_text="Account number the employer uses on your paybill, e.g. EMP-KPLC.")
    contact_name  = models.CharField(max_length=150, blank=True, default="")
    contact_phone = models.CharField(max_length=20, blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    pay_day       = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Day of the month salaries are paid.")
    address       = models.CharField(max_length=255, blank=True, default="")
    notes         = models.TextField(blank=True, default="")
    is_active     = models.BooleanField(default=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"
