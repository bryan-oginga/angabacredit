"""
Kenyan statutory payroll: PAYE, NSSF, SHIF, Affordable Housing Levy and
withholding tax on consultants. Pure functions, no database.

Organisations outside Kenya set up their own deductions instead
(payroll.StatutoryDeduction); compute_custom() works those out — see the
bottom of this file.

Rates are law, not tenant settings, so they live here in one dated table:
when a rate changes, add a new Rates row with the date it takes effect and
every payroll from that month on uses it, while past months recalculate
exactly as they were. Check a new row against the KRA / NSSF / SHA notices
before shipping it.

How one month is worked out (compute()):

    gross taxable   = basic + taxable earnings
    gross pay       = gross taxable + non-taxable earnings (reimbursements)
    NSSF            = 6% Tier I up to the lower limit + 6% Tier II up to the upper limit
    SHIF            = 2.75% of gross taxable, at least KES 300
    Housing levy    = 1.5% of gross taxable (employer matches it)
    taxable pay     = gross taxable − (NSSF + pension, capped) − SHIF − housing levy
                      (SHIF and the levy are deductible since 27 Dec 2024)
    PAYE            = bands on taxable pay − personal relief, never below zero
    net pay         = gross pay − NSSF − SHIF − levy − PAYE − withholding − other deductions
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
ZERO = D("0.00")


def q(v) -> Decimal:
    return D(str(v or 0)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Rates:
    effective: date
    # (upper limit of the band per month, or None for the top band, rate)
    paye_bands: tuple
    personal_relief: Decimal
    nssf_rate: Decimal
    nssf_lower_limit: Decimal     # Tier I ceiling
    nssf_upper_limit: Decimal     # Tier II ceiling
    shif_rate: Decimal
    shif_minimum: Decimal
    housing_levy_rate: Decimal
    pension_deduction_cap: Decimal  # NSSF + registered pension, deductible per month
    disability_exemption: Decimal   # income exempt from PAYE with a disability certificate
    withholding_rate: Decimal       # resident consultants / professional fees

    @property
    def top_rate(self) -> Decimal:
        return self.paye_bands[-1][1]


_PAYE_2023 = (
    (D("24000"), D("0.10")),
    (D("32333"), D("0.25")),
    (D("500000"), D("0.30")),
    (D("800000"), D("0.325")),
    (None, D("0.35")),
)

_COMMON = dict(
    paye_bands=_PAYE_2023,
    personal_relief=D("2400"),
    nssf_rate=D("0.06"),
    shif_rate=D("0.0275"),
    shif_minimum=D("300"),
    housing_levy_rate=D("0.015"),
    pension_deduction_cap=D("30000"),
    disability_exemption=D("150000"),
    withholding_rate=D("0.05"),
)

# Oldest first. NSSF Act 2013 phases: year 3 from Feb 2025, year 4 from Feb 2026.
RATE_TABLE = (
    Rates(effective=date(2025, 2, 1), nssf_lower_limit=D("8000"), nssf_upper_limit=D("72000"), **_COMMON),
    Rates(effective=date(2026, 2, 1), nssf_lower_limit=D("9000"), nssf_upper_limit=D("108000"), **_COMMON),
)


def rates_for(period: date) -> Rates:
    """The rates in force in the month that starts on `period` (the earliest row for older months)."""
    current = RATE_TABLE[0]
    for r in RATE_TABLE:
        if r.effective <= period:
            current = r
    return current


@dataclass
class Earning:
    name: str
    amount: Decimal
    taxable: bool = True


@dataclass
class Deduction:
    name: str
    amount: Decimal
    category: str = "other"   # "pension" is deductible before PAYE; everything else after


@dataclass
class Flags:
    paye: bool = True
    nssf: bool = True
    shif: bool = True
    housing_levy: bool = True
    withholding: bool = False
    secondary_employment: bool = False   # no personal relief, taxed at the top rate
    disability_exempt: bool = False


@dataclass
class Result:
    basic_pay: Decimal
    gross_taxable: Decimal
    gross_pay: Decimal
    nssf_employee: Decimal
    nssf_employer: Decimal
    shif: Decimal
    housing_levy: Decimal
    housing_levy_employer: Decimal
    pension_relief: Decimal       # NSSF + pension allowed against taxable pay
    taxable_pay: Decimal
    tax_charged: Decimal
    personal_relief: Decimal
    paye: Decimal
    withholding_tax: Decimal
    other_deductions: Decimal
    net_pay: Decimal
    earnings: list = field(default_factory=list)
    deductions: list = field(default_factory=list)
    # Outside Kenya (compute_custom): one line per StatutoryDeduction, and their totals.
    statutory_lines: list = field(default_factory=list)
    custom_statutory: Decimal = ZERO
    custom_statutory_employer: Decimal = ZERO

    @property
    def statutory_total(self) -> Decimal:
        return (self.nssf_employee + self.shif + self.housing_levy + self.paye + self.withholding_tax
                + self.custom_statutory)

    @property
    def employer_cost(self) -> Decimal:
        return self.gross_pay + self.nssf_employer + self.housing_levy_employer + self.custom_statutory_employer


def nssf(gross: Decimal, rates: Rates) -> Decimal:
    tier1 = min(gross, rates.nssf_lower_limit)
    tier2 = max(ZERO, min(gross, rates.nssf_upper_limit) - rates.nssf_lower_limit)
    return q(tier1 * rates.nssf_rate) + q(tier2 * rates.nssf_rate)


def shif(gross: Decimal, rates: Rates) -> Decimal:
    if gross <= 0:
        return ZERO
    return max(q(gross * rates.shif_rate), rates.shif_minimum)


def band_tax(taxable: Decimal, rates: Rates) -> Decimal:
    return bands_tax(taxable, rates.paye_bands)


def bands_tax(taxable: Decimal, bands) -> Decimal:
    """Marginal tax on `taxable`: bands are (upper limit or None, rate as a fraction), lowest first."""
    tax, lower = ZERO, ZERO
    for upper, rate in bands:
        if taxable <= lower:
            break
        top = taxable if upper is None else min(taxable, upper)
        tax += (top - lower) * rate
        if upper is None:
            break
        lower = upper
    return q(tax)


def compute(basic, earnings, deductions, flags: Flags, rates: Rates) -> Result:
    basic = q(basic)
    earnings = [e for e in earnings if q(e.amount) != 0]
    deductions = [d for d in deductions if q(d.amount) != 0]

    gross_taxable = basic + sum((q(e.amount) for e in earnings if e.taxable), ZERO)
    gross_pay = gross_taxable + sum((q(e.amount) for e in earnings if not e.taxable), ZERO)
    gross_taxable = max(gross_taxable, ZERO)

    nssf_e = nssf(gross_taxable, rates) if flags.nssf else ZERO
    shif_e = shif(gross_taxable, rates) if flags.shif else ZERO
    levy_e = q(gross_taxable * rates.housing_levy_rate) if flags.housing_levy else ZERO

    pension = sum((q(d.amount) for d in deductions if d.category == "pension"), ZERO)
    pension_relief = min(nssf_e + pension, rates.pension_deduction_cap)

    taxable_pay = max(ZERO, gross_taxable - pension_relief - shif_e - levy_e)

    tax_charged = relief = paye = ZERO
    if flags.paye:
        chargeable = taxable_pay
        if flags.disability_exempt:
            chargeable = max(ZERO, chargeable - rates.disability_exemption)
        if flags.secondary_employment:
            tax_charged = q(chargeable * rates.top_rate)
        else:
            tax_charged = band_tax(chargeable, rates)
            relief = min(rates.personal_relief, tax_charged)
        paye = tax_charged - relief

    withholding = q(gross_pay * rates.withholding_rate) if flags.withholding else ZERO
    other = sum((q(d.amount) for d in deductions), ZERO)

    net = gross_pay - nssf_e - shif_e - levy_e - paye - withholding - other

    return Result(
        basic_pay=basic, gross_taxable=gross_taxable, gross_pay=gross_pay,
        nssf_employee=nssf_e, nssf_employer=nssf_e, shif=shif_e,
        housing_levy=levy_e, housing_levy_employer=levy_e,
        pension_relief=pension_relief, taxable_pay=taxable_pay,
        tax_charged=tax_charged, personal_relief=relief, paye=paye,
        withholding_tax=withholding, other_deductions=other, net_pay=net,
        earnings=[{"name": e.name, "amount": str(q(e.amount)), "taxable": e.taxable} for e in earnings],
        deductions=[{"name": d.name, "amount": str(q(d.amount)), "category": d.category} for d in deductions],
    )


# ─── Outside Kenya: the organisation's own deductions ────────────────────────

@dataclass(frozen=True)
class Rule:
    """One payroll.StatutoryDeduction, as plain values (rates as fractions)."""
    id: int
    name: str
    method: str                    # "percent" | "fixed" | "bands"
    employee_rate: Decimal = ZERO
    employer_rate: Decimal = ZERO
    pay_ceiling: Decimal | None = None
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    fixed_employee: Decimal = ZERO
    fixed_employer: Decimal = ZERO
    bands: tuple = ()              # ((upper or None, rate), …)
    relief: Decimal = ZERO
    reduces_taxable_pay: bool = False


def rule_from(row) -> Rule:
    pct = lambda v: D(str(v or 0)) / 100  # noqa: E731
    return Rule(
        id=row.pk, name=row.name, method=row.method,
        employee_rate=pct(row.employee_rate), employer_rate=pct(row.employer_rate),
        pay_ceiling=row.pay_ceiling, minimum=row.minimum, maximum=row.maximum,
        fixed_employee=q(row.fixed_employee), fixed_employer=q(row.fixed_employer),
        bands=tuple((D(str(b["up_to"])) if b.get("up_to") not in (None, "") else None, pct(b.get("rate")))
                    for b in (row.bands or [])),
        relief=q(row.relief), reduces_taxable_pay=row.reduces_taxable_pay,
    )


def _contribution(rule: Rule, gross: Decimal):
    """(employee, employer) for a percent or fixed rule on `gross` taxable pay."""
    if gross <= 0:
        return ZERO, ZERO
    if rule.method == "fixed":
        return rule.fixed_employee, rule.fixed_employer
    base = min(gross, rule.pay_ceiling) if rule.pay_ceiling is not None else gross
    ee, er = q(base * rule.employee_rate), q(base * rule.employer_rate)
    if rule.employee_rate > 0:
        if rule.minimum is not None:
            ee = max(ee, q(rule.minimum))
        if rule.maximum is not None:
            ee = min(ee, q(rule.maximum))
    return ee, er


def compute_custom(basic, earnings, deductions, rules) -> Result:
    """
    A month's pay under the organisation's own deductions (`rules`, already
    filtered to the ones this person pays, in order):

        contributions   percent / fixed rules on gross taxable pay
        taxable pay     gross taxable − pension deductions − employee share of
                        contributions marked reduces_taxable_pay
        income tax      each bands rule on taxable pay, less its relief, never below zero
        net pay         gross pay − every employee share − other deductions

    Kenyan fields stay zero; the lines are in statutory_lines.
    """
    basic = q(basic)
    earnings = [e for e in earnings if q(e.amount) != 0]
    deductions = [d for d in deductions if q(d.amount) != 0]

    gross_taxable = basic + sum((q(e.amount) for e in earnings if e.taxable), ZERO)
    gross_pay = gross_taxable + sum((q(e.amount) for e in earnings if not e.taxable), ZERO)
    gross_taxable = max(gross_taxable, ZERO)

    lines, pre_tax = {}, ZERO
    for r in rules:
        if r.method == "bands":
            continue
        ee, er = _contribution(r, gross_taxable)
        if r.reduces_taxable_pay:
            pre_tax += ee
        lines[r.id] = {"id": r.id, "name": r.name, "employee": ee, "employer": er, "is_tax": False}

    pension = sum((q(d.amount) for d in deductions if d.category == "pension"), ZERO)
    pension_relief = pre_tax + pension
    taxable_pay = max(ZERO, gross_taxable - pension_relief)

    tax_charged = relief = ZERO
    for r in rules:
        if r.method != "bands":
            continue
        charged = bands_tax(taxable_pay, r.bands)
        rel = min(r.relief, charged)
        tax_charged += charged
        relief += rel
        lines[r.id] = {"id": r.id, "name": r.name, "employee": charged - rel, "employer": ZERO, "is_tax": True}

    ordered = [lines[r.id] for r in rules if r.id in lines]
    ordered = [ln for ln in ordered if ln["employee"] or ln["employer"]]
    employee_total = sum((ln["employee"] for ln in ordered), ZERO)
    employer_total = sum((ln["employer"] for ln in ordered), ZERO)
    other = sum((q(d.amount) for d in deductions), ZERO)
    net = gross_pay - employee_total - other

    return Result(
        basic_pay=basic, gross_taxable=gross_taxable, gross_pay=gross_pay,
        nssf_employee=ZERO, nssf_employer=ZERO, shif=ZERO, housing_levy=ZERO, housing_levy_employer=ZERO,
        pension_relief=pension_relief, taxable_pay=taxable_pay,
        tax_charged=tax_charged, personal_relief=relief, paye=ZERO, withholding_tax=ZERO,
        other_deductions=other, net_pay=net,
        earnings=[{"name": e.name, "amount": str(q(e.amount)), "taxable": e.taxable} for e in earnings],
        deductions=[{"name": d.name, "amount": str(q(d.amount)), "category": d.category} for d in deductions],
        statutory_lines=[{**ln, "employee": str(ln["employee"]), "employer": str(ln["employer"])} for ln in ordered],
        custom_statutory=employee_total, custom_statutory_employer=employer_total,
    )
