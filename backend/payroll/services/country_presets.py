"""
Starting statutory deductions for organisations outside Kenya, loaded from
Payroll settings → "Load <country> defaults". They are a starting point, not
law we maintain: once loaded they are the organisation's own rows
(payroll.StatutoryDeduction) to check against the current tax authority
notices and edit. The settings screen says so.

Rates are percentages (5 = 5%). Bands are monthly, marginal, oldest first;
the last band has no upper limit. Last reviewed 2026-12-03.

Left out on purpose: Uganda's Local Service Tax (yearly, by district),
Rwanda's CBHI (0.5% of net pay), Ghana's SSNIT insurable-earnings ceiling and
Zambia (NAPSA's ceiling changes every year) — organisations add those by hand.
"""
from decimal import Decimal

D = Decimal

PRESETS = {
    "UG": [
        dict(name="NSSF", method="percent", employee_rate=D("5"), employer_rate=D("10")),
        dict(name="PAYE", method="bands", bands=[
            {"up_to": "235000", "rate": "0"},
            {"up_to": "335000", "rate": "10"},
            {"up_to": "410000", "rate": "20"},
            {"up_to": "10000000", "rate": "30"},
            {"up_to": None, "rate": "40"},   # 30% + the extra 10% on income above UGX 10m
        ]),
    ],
    "TZ": [
        dict(name="NSSF", method="percent", employee_rate=D("10"), employer_rate=D("10"),
             reduces_taxable_pay=True),
        dict(name="PAYE", method="bands", bands=[
            {"up_to": "270000", "rate": "0"},
            {"up_to": "520000", "rate": "8"},
            {"up_to": "760000", "rate": "20"},
            {"up_to": "1000000", "rate": "25"},
            {"up_to": None, "rate": "30"},
        ]),
        dict(name="SDL (employers with 10+ staff)", method="percent", employer_rate=D("3.5")),
        dict(name="WCF", method="percent", employer_rate=D("0.5")),
    ],
    "RW": [
        dict(name="RSSB pension", method="percent", employee_rate=D("6"), employer_rate=D("6")),
        dict(name="RSSB maternity", method="percent", employee_rate=D("0.3"), employer_rate=D("0.3")),
        dict(name="PAYE", method="bands", bands=[
            {"up_to": "60000", "rate": "0"},
            {"up_to": "100000", "rate": "10"},
            {"up_to": "200000", "rate": "20"},
            {"up_to": None, "rate": "30"},
        ]),
    ],
    "GH": [
        dict(name="SSNIT", method="percent", employee_rate=D("5.5"), employer_rate=D("13"),
             reduces_taxable_pay=True),
        dict(name="PAYE", method="bands", bands=[
            {"up_to": "490", "rate": "0"},
            {"up_to": "600", "rate": "5"},
            {"up_to": "730", "rate": "10"},
            {"up_to": "3896.67", "rate": "17.5"},
            {"up_to": "19896.67", "rate": "25"},
            {"up_to": "50416.67", "rate": "30"},
            {"up_to": None, "rate": "35"},
        ]),
    ],
}


def load_preset(country_code: str) -> list:
    """Add the country's defaults after the organisation's existing deductions. Returns the new rows."""
    from payroll.models import StatutoryDeduction
    rows = PRESETS.get(country_code)
    if not rows:
        return []
    start = (StatutoryDeduction.objects.order_by("-position").values_list("position", flat=True).first() or 0) + 1
    return [StatutoryDeduction.objects.create(position=start + i, preset=country_code, **row)
            for i, row in enumerate(rows)]
