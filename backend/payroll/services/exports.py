"""
CSV files for one payroll: what goes to KRA, NSSF, SHA and the bank (in
Kenya), or to each authority by deduction (statutory, elsewhere).

The columns follow the order of each agency's upload template so they can be
pasted straight in. KRA's P10 is filed through its Excel template on iTax:
paste these rows into the template's "Employee details" sheet.

    EXPORTS[key](run) → (filename, header, rows)
"""
import csv
from decimal import Decimal
from io import StringIO

from payroll.services.documents import gross_taxable

ZERO = Decimal("0.00")


def _split_name(full):
    parts = (full or "").split()
    if len(parts) < 2:
        return full or "", ""
    return parts[-1], " ".join(parts[:-1])  # surname, other names


def _slips(run):
    return list(run.payslips.select_related("employee").order_by("employee_name"))


def _custom_names(slips):
    """Every statutory deduction on these payslips (outside Kenya), in the order they first appear."""
    names = []
    for p in slips:
        for ln in p.statutory_lines or []:
            if ln["name"] not in names:
                names.append(ln["name"])
    return names


def summary(run):
    from payroll.services.payroll_service import kenya_rules
    if not kenya_rules():
        return summary_custom(run)
    header = ["Employee no.", "Name", "KRA PIN", "Days worked", "Basic", "Gross pay", "NSSF", "SHIF",
              "Housing levy", "Taxable pay", "PAYE", "Withholding tax", "Other deductions", "Net pay",
              "Employer NSSF", "Employer housing levy"]
    rows = [[p.employee_no, p.employee_name, p.kra_pin, p.days_worked, p.basic_pay, p.gross_pay, p.nssf_employee,
             p.shif, p.housing_levy, p.taxable_pay, p.paye, p.withholding_tax, p.other_deductions, p.net_pay,
             p.nssf_employer, p.housing_levy_employer] for p in _slips(run)]
    return f"payroll-{run.period:%Y-%m}.csv", header, rows


def summary_custom(run):
    """The summary outside Kenya: a column per statutory deduction (employee share), employer shares after."""
    slips = _slips(run)
    names = _custom_names(slips)
    header = (["Employee no.", "Name", "Tax ID", "Days worked", "Basic", "Gross pay", "Taxable pay"] + names
              + ["Other deductions", "Net pay"] + [f"Employer {n}" for n in names])
    rows = []
    for p in slips:
        by = {ln["name"]: ln for ln in p.statutory_lines or []}
        rows.append([p.employee_no, p.employee_name, p.kra_pin, p.days_worked, p.basic_pay, p.gross_pay,
                     p.taxable_pay]
                    + [Decimal(by[n]["employee"]) if n in by else ZERO for n in names]
                    + [p.other_deductions, p.net_pay]
                    + [Decimal(by[n]["employer"]) if n in by else ZERO for n in names])
    return f"payroll-{run.period:%Y-%m}.csv", header, rows


def statutory(run):
    """Outside Kenya: one row per person per statutory deduction — what to remit to each authority."""
    header = ["Deduction", "Employee no.", "Name", "ID number", "Tax ID", "Social security no.", "Gross pay",
              "Employee share", "Employer share", "Total"]
    slips = _slips(run)
    rows = []
    for name in _custom_names(slips):
        for p in slips:
            for ln in p.statutory_lines or []:
                if ln["name"] != name:
                    continue
                ee, er = Decimal(ln["employee"]), Decimal(ln["employer"])
                rows.append([name, p.employee_no, p.employee_name, p.national_id, p.kra_pin, p.nssf_no,
                             gross_taxable(p), ee, er, ee + er])
    return f"statutory-{run.period:%Y-%m}.csv", header, rows


def p10(run):
    """KRA P10 'Employee details' sheet (primary/secondary employees on PAYE)."""
    header = ["PIN of employee", "Name of employee", "Residential status", "Type of employee",
              "Basic salary", "Housing allowance", "Transport allowance", "Leave pay", "Overtime allowance",
              "Director's fee", "Lump sum payment", "Other allowance", "Total cash pay",
              "Value of car benefit", "Other non-cash benefits", "Total non-cash pay", "Global income",
              "Type of housing", "Rent of house", "Computed rent of house", "Rent recovered", "Net value of housing",
              "Total gross pay", "NSSF & pension contribution", "SHIF contribution", "Housing levy contribution",
              "Taxable pay", "Tax payable", "Monthly personal relief", "PAYE tax"]
    rows = []
    for p in _slips(run):
        if not p.employee.apply_paye:
            continue
        by_kind = {"house": ZERO, "transport": ZERO, "overtime": ZERO, "other": ZERO}
        for e in p.earnings:
            if not e.get("taxable", True):
                continue
            name = e["name"].lower()
            key = ("house" if "house" in name or "housing" in name else
                   "transport" if "transport" in name or "commut" in name else
                   "overtime" if "overtime" in name else "other")
            by_kind[key] += Decimal(e["amount"])
        gross = gross_taxable(p)
        rows.append([
            p.kra_pin, p.employee_name, "Resident",
            "Secondary Employee" if p.employee.secondary_employment else "Primary Employee",
            p.basic_pay, by_kind["house"], by_kind["transport"], ZERO, by_kind["overtime"],
            ZERO, ZERO, by_kind["other"], gross,
            ZERO, ZERO, ZERO, ZERO,
            "Benefit not given", ZERO, ZERO, ZERO, ZERO,
            gross, p.pension_relief, p.shif, p.housing_levy,
            p.taxable_pay, p.tax_charged, p.personal_relief, p.paye,
        ])
    return f"p10-{run.period:%Y-%m}.csv", header, rows


def nssf(run):
    header = ["Payroll number", "Surname", "Other names", "ID number", "KRA PIN", "NSSF number", "Gross pay",
              "Employee contribution", "Employer contribution", "Total"]
    rows = []
    for p in _slips(run):
        if not p.nssf_employee:
            continue
        surname, other = _split_name(p.employee_name)
        rows.append([p.employee_no, surname, other, p.national_id, p.kra_pin, p.nssf_no, gross_taxable(p),
                     p.nssf_employee, p.nssf_employer, p.nssf_employee + p.nssf_employer])
    return f"nssf-{run.period:%Y-%m}.csv", header, rows


def shif(run):
    header = ["Payroll number", "First name", "Last name", "ID number", "KRA PIN", "SHIF number",
              "Gross pay", "Contribution", "Phone"]
    rows = []
    for p in _slips(run):
        if not p.shif:
            continue
        surname, other = _split_name(p.employee_name)
        rows.append([p.employee_no, other, surname, p.national_id, p.kra_pin, p.shif_no, gross_taxable(p),
                     p.shif, p.employee.phone])
    return f"shif-{run.period:%Y-%m}.csv", header, rows


def housing_levy(run):
    header = ["ID number", "Name", "KRA PIN", "Gross pay", "Employee contribution", "Employer contribution", "Total"]
    rows = [[p.national_id, p.employee_name, p.kra_pin, gross_taxable(p), p.housing_levy, p.housing_levy_employer,
             p.housing_levy + p.housing_levy_employer] for p in _slips(run) if p.housing_levy]
    return f"housing-levy-{run.period:%Y-%m}.csv", header, rows


def payments(run):
    """Who to pay and where: upload to the bank's bulk payment, or work through the M-Pesa list."""
    header = ["Employee no.", "Name", "Method", "Bank", "Branch", "Account number", "Mobile money number", "Net pay"]
    rows = []
    for p in _slips(run):
        e = p.employee
        rows.append([p.employee_no, p.employee_name, e.get_payment_method_display(), e.bank_name, e.bank_branch,
                     e.bank_account_no, e.mpesa_phone or e.phone, p.net_pay])
    return f"payments-{run.period:%Y-%m}.csv", header, rows


EXPORTS = {
    "summary": summary, "p10": p10, "nssf": nssf, "shif": shif, "housing_levy": housing_levy, "payments": payments,
    "statutory": statutory,
}
KENYA_EXPORTS = {"p10", "nssf", "shif", "housing_levy"}


def to_csv(header, rows) -> str:
    buf = StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()
