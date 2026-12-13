"""
Statutory deductions for organisations outside Kenya.

Kenya's PAYE / NSSF / SHIF / Housing Levy are law we keep in code
(payroll/services/statutory.py RATE_TABLE). Every other country's are set up
by the organisation itself, here: a list of deductions, each worked out one
of three ways —

    percent  employee_rate % (and employer_rate %) of gross taxable pay,
             up to pay_ceiling when set, kept between minimum and maximum
    fixed    a flat amount a month (employee and/or employer)
    bands    income tax: marginal bands on taxable pay, less a monthly relief

Taxable pay for the bands is gross taxable pay less pension deductions and
the employee share of every deduction marked reduces_taxable_pay (e.g.
Tanzania's NSSF). Country defaults (payroll/services/country_presets.py)
can be loaded as a starting point and edited.

A deduction a person shouldn't pay is listed in Employee.statutory_exempt
(with the reason in exemption_note). Consultants pay none unless
applies_to_consultants is set.
"""
from decimal import Decimal

from django.db import models


class StatutoryDeduction(models.Model):

    class Method(models.TextChoices):
        PERCENT = "percent", "Percentage of pay"
        FIXED = "fixed", "Fixed amount"
        BANDS = "bands", "Income tax bands"

    name = models.CharField(max_length=80)
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.PERCENT)

    # percent: rates as percentages (5 = 5%)
    employee_rate = models.DecimalField(max_digits=7, decimal_places=4, default=Decimal("0"))
    employer_rate = models.DecimalField(max_digits=7, decimal_places=4, default=Decimal("0"))
    pay_ceiling = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                      help_text="The rate applies to pay up to this amount a month.")
    minimum = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                  help_text="Least the employee pays a month.")
    maximum = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                  help_text="Most the employee pays a month.")
    # fixed
    fixed_employee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    fixed_employer = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    # bands: [{"up_to": "235000" | null, "rate": "10"}], oldest band first, rates in %
    bands = models.JSONField(default=list, blank=True)
    relief = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"),
                                 help_text="Monthly relief taken off the tax worked out from the bands.")

    reduces_taxable_pay = models.BooleanField(
        default=False, help_text="The employee's share comes off pay before income tax is worked out.")
    applies_to_consultants = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)
    # Which country's defaults it came from ("" when added by hand).
    preset = models.CharField(max_length=2, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "id"]

    @property
    def is_tax(self) -> bool:
        return self.method == self.Method.BANDS

    def __str__(self):
        return self.name
