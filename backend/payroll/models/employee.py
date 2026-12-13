"""
The people on the payroll and what they're paid.

An Employee is anyone the organisation pays a salary to. Most are staff who
log in (linked to their TenantUser), but cleaners, drivers or guards who never
use the system are employees too, so the link is optional and the employee
keeps their own name and contact details.

Statutory deductions follow the employment type (a consultant gets 5%
withholding tax instead of PAYE/NSSF/SHIF/levy). They can be switched off
for one person only with a reason (exemption_note), so a switched-off
deduction always has a paper trail.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from encrypted_model_fields.fields import EncryptedCharField


class EmploymentType(models.TextChoices):
    PERMANENT = "permanent", "Permanent"
    CONTRACT = "contract", "Fixed-term contract"
    CASUAL = "casual", "Casual"
    INTERN = "intern", "Intern"
    CONSULTANT = "consultant", "Consultant"


# Statutory switches each employment type starts with.
TYPE_DEFAULTS = {
    EmploymentType.CONSULTANT: dict(apply_paye=False, apply_nssf=False, apply_shif=False,
                                    apply_housing_levy=False, apply_withholding=True),
}
STANDARD_DEFAULTS = dict(apply_paye=True, apply_nssf=True, apply_shif=True,
                         apply_housing_levy=True, apply_withholding=False)


def statutory_defaults(employment_type) -> dict:
    return dict(TYPE_DEFAULTS.get(employment_type, STANDARD_DEFAULTS))


class Employee(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        EXITED = "exited", "Left"

    class PaymentMethod(models.TextChoices):
        BANK = "bank", "Bank transfer"
        MPESA = "mpesa", "M-Pesa"
        CASH = "cash", "Cash"

    employee_no = models.CharField(max_length=30, unique=True)
    staff = models.OneToOneField(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="employee_record",
    )
    # Their client record, when they borrow from the organisation: staff loans
    # can then be deducted from salary (PayItem.loan).
    member = models.ForeignKey(
        "members.Member", on_delete=models.SET_NULL, null=True, blank=True, related_name="employee_records",
    )

    first_name = models.CharField(max_length=150)
    middle_name = models.CharField(max_length=150, blank=True, default="")
    last_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    national_id = models.CharField(max_length=20, blank=True, default="")
    kra_pin = models.CharField(max_length=20, blank=True, default="")
    nssf_no = models.CharField(max_length=30, blank=True, default="")
    shif_no = models.CharField(max_length=30, blank=True, default="")

    job_title = models.CharField(max_length=120, blank=True, default="")
    department = models.CharField(max_length=120, blank=True, default="")
    branch = models.ForeignKey("branch.Branch", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    employment_type = models.CharField(max_length=20, choices=EmploymentType.choices,
                                       default=EmploymentType.PERMANENT)
    date_joined = models.DateField()
    date_left = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE, db_index=True)

    basic_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices, default=PaymentMethod.BANK)
    bank_name = models.CharField(max_length=120, blank=True, default="")
    bank_branch = models.CharField(max_length=120, blank=True, default="")
    bank_account_no = EncryptedCharField(max_length=40, blank=True, default="")
    mpesa_phone = models.CharField(max_length=20, blank=True, default="")

    # Statutory switches (see statutory_defaults)
    apply_paye = models.BooleanField(default=True)
    apply_nssf = models.BooleanField(default=True)
    apply_shif = models.BooleanField(default=True)
    apply_housing_levy = models.BooleanField(default=True)
    apply_withholding = models.BooleanField(default=False)
    secondary_employment = models.BooleanField(
        default=False, help_text="This is their second job: no personal relief, PAYE at the top rate.")
    disability_exempt = models.BooleanField(
        default=False, help_text="Has a KRA disability exemption: the first KES 150,000 a month is tax free.")
    disability_cert_no = models.CharField(max_length=50, blank=True, default="")
    # Outside Kenya: ids of the organisation's StatutoryDeductions this person doesn't pay.
    statutory_exempt = models.JSONField(default=list, blank=True)
    exemption_note = models.CharField(
        max_length=255, blank=True, default="",
        help_text="Why a statutory deduction is switched off for this person.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        ordering = ["first_name", "last_name", "id"]

    @property
    def full_name(self):
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)

    @property
    def statutory_overridden(self) -> list:
        """Statutory switches that differ from what this employment type normally gets."""
        defaults = statutory_defaults(self.employment_type)
        return [k for k, v in defaults.items() if getattr(self, k) != v]

    def __str__(self):
        return f"{self.employee_no} {self.full_name}"

    @classmethod
    def next_number(cls) -> str:
        n = cls.objects.count() + 1
        while cls.objects.filter(employee_no=f"EMP-{n:04d}").exists():
            n += 1
        return f"EMP-{n:04d}"


class PayItem(models.Model):
    """
    A regular allowance or deduction on one person's pay: house allowance,
    SACCO contribution, a staff loan repayment, a salary advance being
    recovered over three months. A one-off (bonus, fine) starts and ends in
    the same month.
    """

    class Kind(models.TextChoices):
        EARNING = "earning", "Earning"
        DEDUCTION = "deduction", "Deduction"

    class Category(models.TextChoices):
        # earnings
        ALLOWANCE = "allowance", "Allowance"
        OVERTIME = "overtime", "Overtime"
        COMMISSION = "commission", "Commission"
        BONUS = "bonus", "Bonus"
        REIMBURSEMENT = "reimbursement", "Reimbursement (not taxed)"
        # deductions
        LOAN = "loan", "Staff loan repayment"
        ADVANCE = "advance", "Salary advance recovery"
        PENSION = "pension", "Pension (before tax)"
        SACCO = "sacco", "SACCO"
        WELFARE = "welfare", "Welfare"
        HELB = "helb", "HELB"
        INSURANCE = "insurance", "Insurance"
        OTHER = "other", "Other"

    EARNING_CATEGORIES = ("allowance", "overtime", "commission", "bonus", "reimbursement", "other")
    DEDUCTION_CATEGORIES = ("loan", "advance", "pension", "sacco", "welfare", "helb", "insurance", "other")

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="pay_items")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    name = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Earnings only. Reimbursements are never taxed.
    taxable = models.BooleanField(default=True)
    # Deductions of category "loan": the loan the money is repaid to when the payroll is paid.
    loan = models.ForeignKey("loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="payroll_deductions")

    # First day of the first and last month it applies to (no end = every month).
    start_period = models.DateField()
    end_period = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        ordering = ["kind", "name", "id"]

    def applies_to(self, period) -> bool:
        return self.is_active and self.start_period <= period and (self.end_period is None or self.end_period >= period)

    def __str__(self):
        return f"{self.get_kind_display()} {self.name} {self.amount} for {self.employee_id}"
