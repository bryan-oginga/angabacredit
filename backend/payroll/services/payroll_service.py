"""
Running a month's payroll. See payroll/models/run.py for the life cycle.

    PayrollService.create(period, user)     new draft, calculated straight away
    PayrollService.calculate(run)           rebuild a draft's payslips from the employees now
    PayrollService.approve(run, user)       freeze it (blocked while a payslip has a blocking problem)
    PayrollService.reopen(run, user)        back to draft
    PayrollService.mark_paid(run, user, …)  post the books, repay staff loans, email payslips
    PayrollService.cancel(run, user)        drop an unpaid payroll

Books, when the organisation has accounting on (one entry per payroll):

    Dr 5050 Salaries & Wages           gross pay
    Dr 5060 Employer Contributions     employer NSSF + employer housing levy (+ employer
                                       share of the organisation's own deductions)
        Cr 2310 PAYE Payable           PAYE
        Cr 2315 Withholding Tax Payable
        Cr 2320 NSSF Payable           employee + employer
        Cr 2330 SHIF Payable
        Cr 2340 Housing Levy Payable   employee + employer
        Cr 2360 Statutory Deductions Payable  outside Kenya: the organisation's own
                                       statutory deductions, employee + employer
        Cr 2350 Staff Deductions Payable  SACCO, welfare, HELB… (owed on to others)
        Cr 2300 Payroll Clearing       staff loan repayments; each loan repayment then
                                       posts Dr 2300 Cr 1210, so the clearing account nets to 0
        Cr cash / bank / M-Pesa        net pay
"""
import calendar
import logging
from datetime import date
from decimal import Decimal

from django.db import connection, transaction
from django.utils import timezone

from payroll.models import Employee, PayItem, PayrollRun, PayrollSettings, Payslip, StatutoryDeduction
from payroll.services import statutory as st

logger = logging.getLogger("payroll")

ZERO = Decimal("0.00")
S = PayrollRun.Status


class PayrollError(ValueError):
    """A step that isn't allowed right now — the message is shown to the user."""


# ─── Which rules ─────────────────────────────────────────────────────────────

def payroll_country() -> str:
    """The organisation's country (Settings → Localization), e.g. "KE", "UG"."""
    from settings.models.localization_settings import LocalizationSettings
    try:
        return LocalizationSettings.objects.values_list("country_code", flat=True).first() or "UG"
    except Exception:
        return "UG"


def kenya_rules() -> bool:
    """Kenyan PAYE/NSSF/SHIF/levy in Kenya; the organisation's own StatutoryDeductions anywhere else."""
    return payroll_country() == "KE"


def money_symbol() -> str:
    from settings.utils import tenant_currency_symbol
    return tenant_currency_symbol()


# ─── Periods ─────────────────────────────────────────────────────────────────

def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(period: date) -> date:
    return period.replace(day=calendar.monthrange(period.year, period.month)[1])


def parse_period(value) -> date | None:
    """'YYYY-MM' (or a date) → the first of that month, else None."""
    if isinstance(value, date):
        return month_start(value)
    try:
        y, m = str(value or "").split("-")[:2]
        return date(int(y), int(m), 1)
    except (TypeError, ValueError):
        return None


def employees_for(period: date):
    """Everyone employed for at least one day of the month."""
    from django.db.models import Q
    return (Employee.objects
            .filter(date_joined__lte=month_end(period))
            .filter(Q(date_left__isnull=True) | Q(date_left__gte=period))
            .exclude(status=Employee.Status.EXITED, date_left__isnull=True))


# ─── Accounts ────────────────────────────────────────────────────────────────

CLEARING, PAYE, WHT, NSSF, SHIF, LEVY, OTHER_DED = "2300", "2310", "2315", "2320", "2330", "2340", "2350"
STATUTORY = "2360"
SALARIES, EMPLOYER_COST = "5050", "5060"
PAYROLL_ACCOUNTS = [
    (CLEARING, "Payroll Clearing", "liability", "Staff loan repayments deducted from salary, until applied to the loans"),
    (PAYE, "PAYE Payable", "liability", "Deducted from salaries, owed to KRA"),
    (WHT, "Withholding Tax Payable", "liability", "Deducted from consultants' fees, owed to KRA"),
    (NSSF, "NSSF Payable", "liability", "Employee and employer NSSF, owed to NSSF"),
    (SHIF, "SHIF Payable", "liability", "Deducted from salaries, owed to SHA"),
    (LEVY, "Housing Levy Payable", "liability", "Employee and employer Affordable Housing Levy, owed to KRA"),
    (OTHER_DED, "Staff Deductions Payable", "liability", "SACCO, welfare and other salary deductions owed on"),
    (STATUTORY, "Statutory Deductions Payable", "liability",
     "Income tax, social security and other statutory deductions owed to the authorities"),
    (SALARIES, "Salaries & Wages", "expense", "Gross pay"),
    (EMPLOYER_COST, "Employer Payroll Contributions", "expense", "Employer NSSF and other contributions"),
]
PAY_FROM_ACCOUNT = {"cash": "1010", "mpesa": "1020", "bank": "1030"}


KENYA_ACCOUNTS = {PAYE, WHT, NSSF, SHIF, LEVY}


def ensure_payroll_accounts():
    from finance.models.accounting import Account
    kenya = kenya_rules()
    for code, name, type_, description in PAYROLL_ACCOUNTS:
        if not kenya and code in KENYA_ACCOUNTS:
            continue
        acct, _ = Account.objects.get_or_create(code=code, defaults={
            "name": name, "type": type_, "is_system": True, "description": description,
        })
        if acct.type != type_:
            raise PayrollError(
                f"Account {code} is already used for '{acct.name}'. Payroll needs {code} for {name}; "
                "rename that account's code in Accounting first.")


def _journal_lines(run, paid_from):
    agg = {k: ZERO for k in ("gross", "employer", "paye", "wht", "nssf", "shif", "levy", "statutory",
                             "other", "loans", "net")}
    for p in run.payslips.all():
        agg["gross"] += p.gross_pay
        agg["employer"] += p.nssf_employer + p.housing_levy_employer + p.custom_statutory_employer
        agg["statutory"] += p.custom_statutory + p.custom_statutory_employer
        agg["paye"] += p.paye
        agg["wht"] += p.withholding_tax
        agg["nssf"] += p.nssf_employee + p.nssf_employer
        agg["shif"] += p.shif
        agg["levy"] += p.housing_levy + p.housing_levy_employer
        agg["other"] += p.other_deductions - p.loan_deductions
        agg["loans"] += p.loan_deductions
        agg["net"] += p.net_pay
    kenya_lines = [
        {"account": PAYE, "credit": agg["paye"]},
        {"account": WHT, "credit": agg["wht"]},
        {"account": NSSF, "credit": agg["nssf"]},
        {"account": SHIF, "credit": agg["shif"]},
        {"account": LEVY, "credit": agg["levy"]},
    ]
    return [
        {"account": SALARIES, "debit": agg["gross"], "memo": "Gross pay"},
        {"account": EMPLOYER_COST, "debit": agg["employer"], "memo": "Employer contributions"},
        # Only lines with money: outside Kenya the KRA accounts don't exist.
        *[ln for ln in kenya_lines if ln["credit"]],
        *([{"account": STATUTORY, "credit": agg["statutory"]}] if agg["statutory"] else []),
        {"account": OTHER_DED, "credit": agg["other"]},
        {"account": CLEARING, "credit": agg["loans"], "memo": "Staff loan repayments"},
        {"account": PAY_FROM_ACCOUNT.get(paid_from, "1030"), "credit": agg["net"], "memo": "Net pay"},
    ]


def post_payroll(run):
    """Write the payroll's journal entry (raises on failure). Idempotent per run."""
    from finance.services import accounting_service as acc
    ensure_payroll_accounts()
    acc.ensure_account(PAY_FROM_ACCOUNT.get(run.paid_from, "1030"))
    return acc.post(
        date=run.pay_date, memo=f"Payroll {run.period:%B %Y}", lines=_journal_lines(run, run.paid_from),
        source_type="payroll", source_id=run.pk, reference=run.payment_reference,
    )


def post_journal(run):
    """Hook: post when accounting is on; a failure is logged for `accounting_retry` and never blocks payment."""
    from finance.services import accounting_service as acc
    if not acc.is_enabled():
        return None
    return acc._guarded("payroll", run.pk, post_payroll, run)


# ─── Building a payslip ──────────────────────────────────────────────────────

REPAYABLE = ("Disbursed", "Active", "Written_Off")


def _flags(e: Employee) -> st.Flags:
    return st.Flags(
        paye=e.apply_paye, nssf=e.apply_nssf, shif=e.apply_shif, housing_levy=e.apply_housing_levy,
        withholding=e.apply_withholding, secondary_employment=e.secondary_employment,
        disability_exempt=e.disability_exempt,
    )


def _loan_amount(item, warnings):
    loan = item.loan
    if loan is None:
        warnings.append(f"{item.name}: no loan picked, so nothing will be repaid. Deducted anyway.")
        return st.q(item.amount)
    if loan.loan_status not in REPAYABLE:
        warnings.append(f"{item.name}: loan {loan.application_ref} is {loan.get_loan_status_display().lower()}, "
                        "so it was left out.")
        return ZERO
    outstanding = st.q(loan.outstanding_balance)
    if outstanding <= 0:
        warnings.append(f"{item.name}: loan {loan.application_ref} is fully paid, so it was left out.")
        return ZERO
    if item.amount > outstanding:
        warnings.append(f"{item.name}: only {outstanding:,.2f} left on loan {loan.application_ref}, "
                        "so that's all that was deducted.")
        return outstanding
    return st.q(item.amount)


def custom_rules():
    """The organisation's active StatutoryDeductions (outside Kenya), in order."""
    return list(StatutoryDeduction.objects.filter(is_active=True))


def _rules_for(e: Employee, rules) -> list:
    """The rules this person pays: none they're exempt from, and consultants only where set."""
    exempt = {int(i) for i in (e.statutory_exempt or []) if str(i).isdigit()}
    consultant = e.employment_type == "consultant"
    return [st.rule_from(r) for r in rules
            if r.pk not in exempt and (not consultant or r.applies_to_consultants)]


def build_payslip(run: PayrollRun, e: Employee, rates: st.Rates, items=None, rules=None) -> Payslip:
    """`rules`: the organisation's StatutoryDeductions — given outside Kenya, None in Kenya."""
    period, end = run.period, month_end(run.period)
    days_in_period = end.day
    first = max(period, e.date_joined)
    last = min(end, e.date_left) if e.date_left else end
    days_worked = max(0, (last - first).days + 1)

    warnings = []
    basic = st.q(e.basic_salary)
    if days_worked < days_in_period:
        basic = st.q(e.basic_salary * days_worked / days_in_period)
        warnings.append(f"Basic pay worked out for {days_worked} of {days_in_period} days "
                        f"({'joined' if first > period else 'left'} this month).")

    # Angaba HR: approved unpaid leave comes off basic pay, a day's pay per leave day.
    from hrm.services import unpaid_leave_days
    unpaid = unpaid_leave_days(e, first, last) if days_worked else ZERO
    if unpaid > 0:
        paid_days = max(ZERO, Decimal(days_worked) - unpaid)
        basic = st.q(e.basic_salary * paid_days / days_in_period)
        days_worked = int(paid_days)
        warnings.append(f"{unpaid} day(s) of unpaid leave taken off basic pay.")

    items = items if items is not None else [i for i in e.pay_items.select_related("loan") if i.applies_to(period)]
    earnings, deductions, ded_meta = [], [], []
    for i in items:
        if i.kind == PayItem.Kind.EARNING:
            taxable = i.taxable and i.category != PayItem.Category.REIMBURSEMENT
            earnings.append(st.Earning(i.name, st.q(i.amount), taxable))
        else:
            amount = _loan_amount(i, warnings) if i.category == PayItem.Category.LOAN else st.q(i.amount)
            if amount <= 0:
                continue
            deductions.append(st.Deduction(i.name, amount, i.category))
            ded_meta.append({"item_id": i.pk, "loan_id": i.loan_id if i.category == "loan" else None,
                             "loan_ref": i.loan.application_ref if i.category == "loan" and i.loan else ""})

    if rules is None:
        r = st.compute(basic, earnings, deductions, _flags(e), rates)
    else:
        r = st.compute_custom(basic, earnings, deductions, _rules_for(e, rules))
    deduction_rows = [{**row, **meta} for row, meta in zip(r.deductions, ded_meta)]
    loan_total = sum((Decimal(d["amount"]) for d in deduction_rows if d.get("loan_id")), ZERO)

    if rules is None and e.apply_paye and not e.kra_pin:
        warnings.append("No KRA PIN: needed for the P10 return.")
    if r.net_pay < 0:
        warnings.append("Net pay is below zero. Reduce the deductions before approving.")
    elif r.gross_pay > 0 and r.net_pay < st.q(r.gross_pay / 3):
        warnings.append("Deductions take more than two-thirds of pay (Employment Act s.19)." if rules is None
                        else "Deductions take more than two-thirds of pay.")

    return Payslip(
        run=run, employee=e, employee_no=e.employee_no, employee_name=e.full_name, kra_pin=e.kra_pin,
        national_id=e.national_id, nssf_no=e.nssf_no, shif_no=e.shif_no, job_title=e.job_title,
        department=e.department, employment_type=e.employment_type, payment_method=e.payment_method,
        days_worked=days_worked, days_in_period=days_in_period,
        basic_pay=r.basic_pay, gross_pay=r.gross_pay, taxable_pay=r.taxable_pay, pension_relief=r.pension_relief,
        nssf_employee=r.nssf_employee, nssf_employer=r.nssf_employer, shif=r.shif,
        housing_levy=r.housing_levy, housing_levy_employer=r.housing_levy_employer,
        tax_charged=r.tax_charged, personal_relief=r.personal_relief, paye=r.paye,
        withholding_tax=r.withholding_tax, other_deductions=r.other_deductions, loan_deductions=loan_total,
        statutory_lines=r.statutory_lines, custom_statutory=r.custom_statutory,
        custom_statutory_employer=r.custom_statutory_employer, net_pay=r.net_pay, earnings=r.earnings, deductions=deduction_rows, warnings=warnings,
    )


def blocking_problems(run) -> list:
    return [f"{p.employee_name}: net pay is below zero." for p in run.payslips.all() if p.net_pay < 0]


def _set_totals(run):
    slips = list(run.payslips.all())
    run.employee_count = len(slips)
    run.total_gross = sum((p.gross_pay for p in slips), ZERO)
    run.total_net = sum((p.net_pay for p in slips), ZERO)
    run.total_paye = sum((p.paye for p in slips), ZERO)
    run.total_nssf = sum((p.nssf_employee + p.nssf_employer for p in slips), ZERO)
    run.total_shif = sum((p.shif for p in slips), ZERO)
    run.total_housing_levy = sum((p.housing_levy + p.housing_levy_employer for p in slips), ZERO)
    run.total_withholding = sum((p.withholding_tax for p in slips), ZERO)
    run.total_other_deductions = sum((p.other_deductions for p in slips), ZERO)
    run.total_custom_statutory = sum((p.custom_statutory for p in slips), ZERO)
    run.total_custom_employer = sum((p.custom_statutory_employer for p in slips), ZERO)
    run.total_employer_cost = sum((p.gross_pay + p.nssf_employer + p.housing_levy_employer
                                   + p.custom_statutory_employer for p in slips), ZERO)


# ─── Life cycle ──────────────────────────────────────────────────────────────

def _log(action, summary, run):
    from tenantaudit.activity import log_event
    log_event("staff", action, summary, object_type="PayrollRun", object_id=run.pk,
              object_label=f"Payroll {run.period:%B %Y}")


class PayrollService:

    @staticmethod
    def create(period: date, user=None) -> PayrollRun:
        period = month_start(period)
        if PayrollRun.objects.filter(period=period).exclude(status=S.CANCELLED).exists():
            raise PayrollError(f"There's already a payroll for {period:%B %Y}.")
        with transaction.atomic():
            run = PayrollRun.objects.create(period=period, created_by=user)
            run = PayrollService.calculate(run)  # the calculated copy, with its totals
        _log("payroll_create", f"Started the {period:%B %Y} payroll", run)
        return run

    @staticmethod
    def calculate(run: PayrollRun) -> PayrollRun:
        if run.status != S.DRAFT:
            raise PayrollError("Only a draft payroll can be recalculated. Reopen it first.")
        rates = st.rates_for(run.period)
        rules = None if kenya_rules() else custom_rules()
        with transaction.atomic():
            run = PayrollRun.objects.select_for_update().get(pk=run.pk)
            run.payslips.all().delete()
            employees = employees_for(run.period).prefetch_related("pay_items__loan")
            slips = []
            for e in employees:
                items = [i for i in e.pay_items.all() if i.applies_to(run.period)]
                slips.append(build_payslip(run, e, rates, items, rules))
            Payslip.objects.bulk_create(slips)
            _set_totals(run)
            run.calculated_at = timezone.now()
            run.save()
        return run

    @staticmethod
    def approve(run: PayrollRun, user) -> PayrollRun:
        if run.status != S.DRAFT:
            raise PayrollError("Only a draft payroll can be approved.")
        if not run.payslips.exists():
            raise PayrollError("This payroll has no payslips. Add employees, then recalculate.")
        problems = blocking_problems(run)
        if problems:
            raise PayrollError(" ".join(problems))
        run.status, run.approved_by, run.approved_at = S.APPROVED, user, timezone.now()
        run.save(update_fields=["status", "approved_by", "approved_at"])
        _log("payroll_approve", f"Approved the {run.period:%B %Y} payroll "
                                f"(net pay {money_symbol()} {run.total_net:,.2f}, {run.employee_count} people)", run)
        return run

    @staticmethod
    def reopen(run: PayrollRun, user) -> PayrollRun:
        if run.status != S.APPROVED:
            raise PayrollError("Only an approved payroll that hasn't been paid can be reopened.")
        run.status, run.approved_by, run.approved_at = S.DRAFT, None, None
        run.save(update_fields=["status", "approved_by", "approved_at"])
        _log("payroll_reopen", f"Reopened the {run.period:%B %Y} payroll for changes", run)
        return run

    @staticmethod
    def cancel(run: PayrollRun, user) -> PayrollRun:
        if run.status not in (S.DRAFT, S.APPROVED):
            raise PayrollError("A paid payroll can't be cancelled.")
        run.status, run.cancelled_at = S.CANCELLED, timezone.now()
        run.save(update_fields=["status", "cancelled_at"])
        _log("payroll_cancel", f"Cancelled the {run.period:%B %Y} payroll", run)
        return run

    @staticmethod
    def mark_paid(run: PayrollRun, user, *, pay_date=None, paid_from=None, reference="", send_emails=None):
        if run.status != S.APPROVED:
            raise PayrollError("Approve the payroll before marking it paid.")
        settings = PayrollSettings.get()
        paid_from = paid_from or settings.default_pay_from
        if paid_from not in PAY_FROM_ACCOUNT:
            raise PayrollError("Paid from must be bank, mpesa or cash.")
        from settings.utils import tenant_localdate
        pay_date = pay_date or tenant_localdate()

        with transaction.atomic():
            run = PayrollRun.objects.select_for_update().get(pk=run.pk)
            if run.status != S.APPROVED:
                raise PayrollError("This payroll was changed by someone else. Reload it.")
            run.status, run.paid_by, run.paid_at = S.PAID, user, timezone.now()
            run.pay_date, run.paid_from, run.payment_reference = pay_date, paid_from, (reference or "")[:100]
            run.save()
            post_journal(run)
            loan_problems = PayrollService.repay_loans(run, user)

        _log("payroll_paid", f"Marked the {run.period:%B %Y} payroll paid "
                             f"(net pay {money_symbol()} {run.total_net:,.2f} from {run.get_paid_from_display()})", run)

        if settings.email_payslips if send_emails is None else send_emails:
            schema = connection.schema_name
            transaction.on_commit(lambda: _queue_emails(schema, run.pk))
        return run, loan_problems

    @staticmethod
    def repay_loans(run: PayrollRun, user) -> list:
        """Apply each payslip's staff-loan deductions to the loans. One failing loan never blocks the rest."""
        from loans.models.loan_application import LoanApplication
        from loans.services.manual_repayment_service import record_manual_repayment

        who = (f"{user.tenant_profile.first_name} {user.tenant_profile.last_name}"
               if user is not None and hasattr(user, "tenant_profile") else "Payroll")
        problems = []
        for slip in run.payslips.filter(loan_deductions__gt=0, loans_repaid_at__isnull=True):
            for d in slip.deductions:
                if not d.get("loan_id"):
                    continue
                ref = f"PAYROLL-{run.period:%Y%m}-{slip.employee_no}-{d['loan_id']}"
                try:
                    with transaction.atomic():
                        loan = LoanApplication.objects.get(pk=d["loan_id"])
                        record_manual_repayment(
                            loan=loan, amount=Decimal(d["amount"]), payment_date=run.pay_date,
                            payment_method="payroll", reference=ref,
                            notes=f"Salary deduction, {run.period:%B %Y} payroll",
                            performed_by=who, reject_duplicate_reference=True,
                            audit_metadata={"payroll_run": run.pk, "payslip": slip.pk},
                        )
                except Exception as exc:
                    logger.exception("[Payroll] couldn't repay loan %s from payslip %s", d["loan_id"], slip.pk)
                    problems.append(f"{slip.employee_name}: loan {d.get('loan_ref') or d['loan_id']} "
                                    f"wasn't repaid ({exc}). Record it by hand.")
            slip.loans_repaid_at = timezone.now()
            slip.save(update_fields=["loans_repaid_at"])
        return problems


def _queue_emails(schema, run_id):
    from payroll.tasks import email_payslips
    try:
        email_payslips.delay(schema, run_id)
    except Exception:
        logger.exception("[Payroll] couldn't queue payslip emails for run %s", run_id)
