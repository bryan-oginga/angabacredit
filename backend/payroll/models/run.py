"""
A month's payroll and the payslips in it.

    draft ──approve──▶ approved ──mark paid──▶ paid
      ▲                   │
      └──────reopen───────┘          draft/approved ──cancel──▶ cancelled

A draft is rebuilt from the employees and their pay items whenever someone
presses Recalculate, so edits made during the month all land. Approving
freezes the figures. Marking it paid posts the journal, repays the staff
loans deducted, and emails the payslips. A paid payroll is never changed:
its payslips are the record that P9s and statutory returns are built from.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

ZERO = Decimal("0.00")


def _money(**kw):
    return models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, **kw)


class PayrollSettings(models.Model):
    """Singleton (pk=1): the employer's statutory numbers and how payroll behaves."""

    class PayFrom(models.TextChoices):
        BANK = "bank", "Bank"
        MPESA = "mpesa", "M-Pesa"
        CASH = "cash", "Cash"

    employer_kra_pin = models.CharField(max_length=20, blank=True, default="")
    nssf_employer_no = models.CharField(max_length=30, blank=True, default="")
    shif_employer_no = models.CharField(max_length=30, blank=True, default="")
    default_pay_from = models.CharField(max_length=10, choices=PayFrom.choices, default=PayFrom.BANK)
    email_payslips = models.BooleanField(default=True, help_text="Email each payslip when a payroll is marked paid.")
    payslip_note = models.CharField(max_length=255, blank=True, default="",
                                    help_text="Printed at the bottom of every payslip.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Payroll settings"
        verbose_name_plural = "Payroll settings"

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class PayrollRun(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    period = models.DateField(help_text="First day of the month this payroll is for.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)

    employee_count = models.PositiveIntegerField(default=0)
    total_gross = _money()
    total_net = _money()
    total_paye = _money()
    total_nssf = _money(help_text="Employee + employer.")
    total_shif = _money()
    total_housing_levy = _money(help_text="Employee + employer.")
    total_withholding = _money()
    total_other_deductions = _money()
    # Outside Kenya: the organisation's own statutory deductions (StatutoryDeduction).
    total_custom_statutory = _money(help_text="Employee share.")
    total_custom_employer = _money(help_text="Employer share.")
    total_employer_cost = _money(help_text="Gross pay + every employer contribution.")

    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    calculated_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                blank=True, related_name="+")
    pay_date = models.DateField(null=True, blank=True)
    paid_from = models.CharField(max_length=10, choices=PayrollSettings.PayFrom.choices, blank=True, default="")
    payment_reference = models.CharField(max_length=100, blank=True, default="")
    payslips_emailed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["period"], condition=~Q(status="cancelled"),
                                    name="payroll_one_live_run_per_month"),
        ]

    @property
    def is_editable(self):
        return self.status == self.Status.DRAFT

    def __str__(self):
        return f"Payroll {self.period:%B %Y} ({self.status})"


class Payslip(models.Model):
    """
    One person's pay for one payroll. Every figure, and the employee details
    printed on the slip, are copies taken when the payroll was calculated:
    editing an employee later never rewrites an old payslip.
    """

    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    employee = models.ForeignKey("payroll.Employee", on_delete=models.PROTECT, related_name="payslips")

    # Snapshot of the employee
    employee_no = models.CharField(max_length=30)
    employee_name = models.CharField(max_length=255)
    kra_pin = models.CharField(max_length=20, blank=True, default="")
    national_id = models.CharField(max_length=20, blank=True, default="")
    nssf_no = models.CharField(max_length=30, blank=True, default="")
    shif_no = models.CharField(max_length=30, blank=True, default="")
    job_title = models.CharField(max_length=120, blank=True, default="")
    department = models.CharField(max_length=120, blank=True, default="")
    employment_type = models.CharField(max_length=20, blank=True, default="")
    payment_method = models.CharField(max_length=10, blank=True, default="")

    days_worked = models.PositiveSmallIntegerField(default=0)
    days_in_period = models.PositiveSmallIntegerField(default=0)

    basic_pay = _money()
    gross_pay = _money()
    taxable_pay = _money()
    pension_relief = _money()
    nssf_employee = _money()
    nssf_employer = _money()
    shif = _money()
    housing_levy = _money()
    housing_levy_employer = _money()
    tax_charged = _money()
    personal_relief = _money()
    paye = _money()
    withholding_tax = _money()
    other_deductions = _money()
    loan_deductions = _money(help_text="The part of other_deductions repaid to staff loans.")
    # Outside Kenya: [{id, name, employee, employer, is_tax}] from the organisation's StatutoryDeductions.
    statutory_lines = models.JSONField(default=list, blank=True)
    custom_statutory = _money(help_text="Employee share of statutory_lines.")
    custom_statutory_employer = _money(help_text="Employer share of statutory_lines.")
    net_pay = _money()

    # [{name, amount, taxable, category}] and [{name, amount, category, item_id, loan_id, loan_ref}]
    earnings = models.JSONField(default=list, blank=True)
    deductions = models.JSONField(default=list, blank=True)
    warnings = models.JSONField(default=list, blank=True)

    loans_repaid_at = models.DateTimeField(null=True, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    email_error = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["employee_name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["run", "employee"], name="payslip_once_per_run"),
        ]

    @property
    def total_deductions(self):
        return (self.nssf_employee + self.shif + self.housing_levy + self.paye
                + self.withholding_tax + self.custom_statutory + self.other_deductions)

    def __str__(self):
        return f"Payslip {self.employee_no} {self.run.period:%Y-%m}"
