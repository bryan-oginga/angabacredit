"""
Reconcile a Loandisk migration: what LendPoint now holds vs what Loandisk's
export says, per loan, per borrower, for the ledger and for the portfolio.

Used by LoandiskMigration.run() after importing (inside the dry run's
transaction too, so a preview shows the same report a live run will). The
result is plain JSON (stored on the ImportBatch) and can be written out as an
Excel workbook for both sides to sign off before cutover.

Loandisk's figures are compared on two levels:
  - its schedule (the source of truth we import from) — must match exactly;
  - its loan header / loan list — where Loandisk contradicts its own schedule
    the difference is listed as a "known difference" (already recorded on the
    loan as import_discrepancies), not a mismatch.
"""
import io
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Sum

from legacy_import.loandisk import reader as R

ZERO = Decimal("0.00")


def _d(v):
    return (v or ZERO).quantize(Decimal("0.01"))


def _s(v):
    if isinstance(v, Decimal):
        return f"{v:,.2f}"
    return "" if v is None else str(v)


class _Checks:
    def __init__(self):
        self.count = 0
        self.mismatches = []
        self.known = []

    def eq(self, subject, check, expected, actual, known=False):
        self.count += 1
        if expected == actual:
            return True
        item = {"subject": subject, "check": check, "loandisk": _s(expected), "lendpoint": _s(actual)}
        (self.known if known else self.mismatches).append(item)
        return False


def reconcile(migration):
    from finance.models.general_ledger import GeneralLedger
    from finance.services import accounting_math as am
    from finance.services.accounting_service import _row_state

    export = migration.export
    checks = _Checks()
    loans_out = []
    paid_by_borrower = defaultdict(lambda: ZERO)
    loans_by_borrower = defaultdict(int)
    ledger = _all_entries_by_loan(export)
    portfolio = defaultdict(lambda: ZERO)

    opening = getattr(migration, "opening_balances", False)
    for number, plan in migration.loans.items():
        loan = plan.loan
        quick = plan.quick or {}
        if loan is None and plan.skip:
            continue                      # left in Loandisk on purpose (reported as info)
        if loan is None:
            checks.eq(number, "imported", "yes", "no — " + "; ".join(plan.errors))
            continue
        loan.refresh_from_db()
        rows = list(loan.repayment_schedule.order_by("due_date", "installment_number"))
        credits = GeneralLedger.objects.filter(loan_application=loan, entry_type=GeneralLedger.EntryType.CREDIT)
        paid = _d(credits.aggregate(t=Sum("amount"))["t"])
        n_payments = credits.count()
        total_due = _d(sum((r.total_due for r in rows), ZERO))
        balance = _d(loan.outstanding_balance)
        comps = am.paid_components(_row_state(rows)) if rows else {}

        exp_due = _d(sum((r["principal"] + r["interest"] + r["fees"] + r["penalty"] for r in plan.rows), ZERO))
        exp_paid = _d(sum((r["amount"] for r in plan.repayments), ZERO))
        disbursed = bool(plan.rows)

        checks.eq(number, "principal", _d(plan.principal), _d(loan.principal_amount))
        if opening:
            _opening_checks(checks, number, plan, loan, exp_due, exp_paid)
            loans_out.append(_loan_row(number, plan, loan, total_due, paid, n_payments))
            portfolio["principal"] += _d(loan.principal_amount)
            portfolio["balance"] += _d(loan.outstanding_balance)
            continue
        if disbursed:
            checks.eq(number, "total due (schedule)", exp_due, total_due)
            checks.eq(number, "paid", exp_paid, paid)
            checks.eq(number, "number of repayments", len(plan.repayments), n_payments)
            restructured = plan.status == "Restructured"
            # Overpaid in Loandisk (negative balance): nothing is owed here; the excess is recorded on the loan.
            reallocated = bool(plan.discrepancies.get("split_reallocated"))
            exp_balance = ZERO if restructured else max(exp_due - exp_paid, ZERO)
            checks.eq(number, "balance (schedule − paid)", exp_balance, balance)
            if plan.schedule and plan.schedule.totals.get("Total Paid"):
                tp = plan.schedule.totals["Total Paid"]
                for ld_key, our_key in (("principal", "principal"), ("interest", "interest"),
                                        ("fees", "fee"), ("penalty", "penalty")):
                    checks.eq(number, f"{ld_key} paid", _d(tp[ld_key]), _d(comps.get(our_key)), known=reallocated)
            terms = plan.schedule.terms if plan.schedule else {}
            header_due = R.amount(terms.get("Total Due Amount"))
            if header_due is not None:
                checks.eq(number, "total due (Loandisk loan header)", header_due, total_due, known=True)
            if quick.get("Paid"):
                checks.eq(number, "paid (Loandisk loan list)", R.amount(quick["Paid"]), paid)
            if quick.get("Balance"):
                checks.eq(number, "balance (Loandisk loan list)", R.amount(quick["Balance"]), balance,
                          known=bool(plan.discrepancies) or restructured)
            full = plan.full or {}
            if full.get("Balance Amount") not in (None, ""):
                checks.eq(number, "balance (Loandisk loans export)", R.amount(full["Balance Amount"]), balance,
                          known=bool(plan.discrepancies) or restructured)
            if number in ledger:
                l = ledger[number]
                checks.eq(number, "released (All Entries)", l.get("released"), _d(loan.principal_amount))
                for ld_key, our_key in (("principal", "principal"), ("interest", "interest"),
                                        ("fees", "fee"), ("penalty", "penalty")):
                    checks.eq(number, f"{ld_key} collected (All Entries)", l.get(ld_key, ZERO), _d(comps.get(our_key)),
                              known=reallocated)

        expected_status = "Closed" if plan.status == "Restructured" else plan.status
        if plan.status in ("Active", "Closed") and disbursed:
            expected_status = "Closed" if exp_due - exp_paid <= ZERO else "Active"
        checks.eq(number, "status", expected_status, loan.loan_status)

        paid_by_borrower[plan.borrower.ref] += paid
        loans_by_borrower[plan.borrower.ref] += 1
        portfolio["principal"] += _d(loan.principal_amount)
        portfolio["paid"] += paid
        portfolio["total_due"] += total_due
        portfolio["balance"] += balance
        loans_out.append({
            "loan": number, "borrower": plan.borrower.full_name, "loandisk_status": plan.source_status,
            "status": loan.loan_status,
            "sub_status": loan.effective_sub_status.name if loan.effective_sub_status else "", "principal": _s(loan.principal_amount), "total_due": _s(total_due),
            "paid": _s(paid), "balance": _s(balance), "repayments": n_payments,
            "loandisk_header_total_due": _s(R.amount((plan.schedule.terms if plan.schedule else {})
                                                     .get("Total Due Amount"))),
            "loandisk_list_balance": quick.get("Balance", ""),
            "discrepancies": plan.discrepancies,
        })

    # Borrowers
    for ref, b in migration.borrowers.items():
        if b.member is None:
            checks.eq(ref, "borrower imported", "yes", "no — " + "; ".join(b.errors))
            continue
        if opening:
            continue                      # paid totals and loan counts are history, left in Loandisk
        if b.raw.get("Total Paid Amount"):
            checks.eq(ref, "borrower total paid", R.amount(b.raw["Total Paid Amount"]), _d(paid_by_borrower[ref]))
        if b.raw.get("Number of Loans"):
            checks.eq(ref, "borrower number of loans", int(b.raw["Number of Loans"]), loans_by_borrower[ref])

    # Portfolio — the loans list footer row, where present
    loans_table = export.table("loans")
    if loans_table and loans_table.footer and not opening:
        f = loans_table.footer[0]
        for key, col in (("principal", "Principal"), ("paid", "Paid")):
            if f.get(col):
                checks.eq("portfolio", f"total {key}", R.amount(f[col]), _d(portfolio[key]))
        for key, col in (("total_due", "Total Due"), ("balance", "Balance")):
            if f.get(col):
                checks.eq("portfolio", f"total {key} (Loandisk list)", R.amount(f[col]), _d(portfolio[key]),
                          known=any(p.discrepancies for p in migration.loans.values()))

    return {
        "checks": checks.count,
        "passed": checks.count - len(checks.mismatches) - len(checks.known),
        "mismatches": checks.mismatches,
        "known_differences": checks.known,
        "loans": loans_out,
        "portfolio": {k: _s(v) for k, v in portfolio.items()},
    }


def _opening_checks(checks, number, plan, loan, exp_due, exp_paid):
    """Opening balance: what's still owed matches Loandisk's schedule (and its own loan figures)."""
    owed = {c: sum((r[c] for r in plan.opening_rows), ZERO) for c in R.COMPONENTS}
    balance = _d(loan.outstanding_balance)
    agreed = plan.discrepancies.get("agreed_balance")
    if agreed:
        # Signed off by the lender: their figure is the one to match; Loandisk's is a known difference.
        checks.eq(number, "opening balance (signed off)", _d(Decimal(agreed["agreed"])), balance)
        checks.eq(number, "opening balance (schedule − paid)", _d(max(exp_due - exp_paid, ZERO)), balance, known=True)
    else:
        checks.eq(number, "opening balance (schedule − paid)", _d(max(exp_due - exp_paid, ZERO)), balance)
    ours = {"principal": ZERO, "interest": ZERO, "fees": ZERO, "penalty": ZERO}
    for r in loan.repayment_schedule.all():
        ours["principal"] += r.principal_due or ZERO
        ours["interest"] += r.interest_due or ZERO
        ours["fees"] += r.fee_due or ZERO
        ours["penalty"] += r.penalty_amount or ZERO
    for comp in R.COMPONENTS:
        checks.eq(number, f"{comp} owed", _d(owed[comp]), _d(ours[comp]))
    header = R.amount((plan.schedule.terms if plan.schedule else {}).get("Balance Amount"))
    if header is not None:
        checks.eq(number, "balance (Loandisk schedule header)", header, balance,
                  known=bool(plan.discrepancies))
    listed = R.amount((plan.full or {}).get("Balance Amount"))
    if listed is not None:
        # The loans export can be days older than the schedules; Past Maturity loans keep growing in Loandisk.
        checks.eq(number, "balance (Loandisk loans export)", listed, balance,
                  known=bool(agreed) or (header is not None and header == balance))
    checks.eq(number, "status", "Written_Off" if plan.status == "Written_Off" else "Active", loan.loan_status)
    sub = loan.effective_sub_status
    if plan.sub_status is not None:
        checks.eq(number, "sub-status", plan.sub_status.name, sub.name if sub else "")


def _loan_row(number, plan, loan, total_due, paid, n_payments):
    return {
        "loan": number, "borrower": plan.borrower.full_name, "loandisk_status": plan.source_status,
        "status": loan.loan_status,
        "sub_status": loan.effective_sub_status.name if loan.effective_sub_status else "",
        "principal": _s(loan.principal_amount), "total_due": _s(total_due), "paid": _s(paid),
        "balance": _s(loan.outstanding_balance), "repayments": n_payments,
        "loandisk_header_total_due": _s(R.amount((plan.schedule.terms if plan.schedule else {})
                                                 .get("Total Due Amount"))),
        "loandisk_list_balance": (plan.full or {}).get("Balance Amount", "") or (plan.quick or {}).get("Balance", ""),
        "discrepancies": plan.discrepancies,
    }


def _all_entries_by_loan(export):
    """Loandisk 'All Entries' accounting report → per loan: released, and collected per component."""
    import re
    types = {"loan released": "released", "principal collections": "principal", "interest collections": "interest",
             "fee collections": "fees", "penalty collections": "penalty"}
    out = defaultdict(lambda: defaultdict(lambda: ZERO))
    for _, rec in export.rows("all_entries"):
        m = re.search(r"Loan #(\d+)", rec.get("Transaction Details", ""))
        key = types.get(" ".join(rec.get("Type", "").lower().split()))
        if not m or not key:
            continue
        value = R.amount(rec.get("Out") if key == "released" else rec.get("In")) or ZERO
        out[m.group(1)][key] += value
    return out


def workbook(result) -> bytes:
    """The migration result (issues + reconciliation) as an .xlsx for sign-off."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    rec = result.get("reconciliation", {})
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    bold = Font(bold=True)
    ws.append(["Loandisk migration", "dry run" if result.get("dry_run") else "imported"])
    ws.append(["Batch", result.get("batch")])
    for k, v in result.get("summary", {}).items():
        ws.append([k.replace("_", " ").capitalize(), v])
    ws.append([])
    ws.append(["Reconciliation checks", rec.get("checks", 0)])
    ws.append(["Passed", rec.get("passed", 0)])
    ws.append(["Mismatches", len(rec.get("mismatches", []))])
    ws.append(["Known differences (Loandisk header vs its own schedule)", len(rec.get("known_differences", []))])
    for k, v in rec.get("portfolio", {}).items():
        ws.append([f"Portfolio {k.replace('_', ' ')}", v])
    ws.column_dimensions["A"].width = 55
    ws.column_dimensions["B"].width = 20

    def sheet(title, header, rows):
        s = wb.create_sheet(title)
        s.append(header)
        for c in s[1]:
            c.font = bold
            c.fill = PatternFill("solid", fgColor="E8EEF7")
        for r in rows:
            s.append(r)
        for i, _ in enumerate(header, start=1):
            s.column_dimensions[s.cell(1, i).column_letter].width = 22
        return s

    sheet("Loans", ["Loan #", "Borrower", "Loandisk status", "LendPoint status", "Sub-status", "Principal", "Total due",
                    "Paid", "Balance", "Repayments", "Loandisk header total due", "Loandisk list balance",
                    "Discrepancies"],
          [[l["loan"], l["borrower"], l["loandisk_status"], l["status"], l.get("sub_status", ""), l["principal"], l["total_due"], l["paid"],
            l["balance"], l["repayments"], l["loandisk_header_total_due"], l["loandisk_list_balance"],
            "; ".join(f"{k}: {v}" for k, v in l["discrepancies"].items())] for l in rec.get("loans", [])])
    sheet("Mismatches", ["Subject", "Check", "Loandisk", "LendPoint"],
          [[m["subject"], m["check"], m["loandisk"], m["lendpoint"]] for m in rec.get("mismatches", [])])
    sheet("Known differences", ["Subject", "Check", "Loandisk", "LendPoint"],
          [[m["subject"], m["check"], m["loandisk"], m["lendpoint"]] for m in rec.get("known_differences", [])])
    sheet("Issues", ["Level", "What", "Ref", "Message"],
          [[i["level"], i["entity"], i["ref"], i["message"]] for i in result.get("issues", [])])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
