"""
Financial statements built from the double-entry journal (finance.models.accounting).

Every function takes a JournalLine queryset that the caller has already
scoped (branch / permissions), so a branch manager's statements cover only
their branch. Amounts are signed on each account's normal side: assets and
expenses debit-positive, liabilities / equity / income credit-positive.

There are no closing entries: the balance sheet shows income − expenses to
date as "Current earnings", which is what makes it balance.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import TruncMonth

from finance.models.accounting import Account, JournalEntry, JournalLine

ZERO = Decimal("0.00")
DEBIT_NORMAL = (Account.Type.ASSET, Account.Type.EXPENSE)
TYPE_ORDER = [Account.Type.ASSET, Account.Type.LIABILITY, Account.Type.EQUITY, Account.Type.INCOME, Account.Type.EXPENSE]


def _d(v):
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


def _balances(lines):
    """account id → (debits, credits)."""
    return {
        r["account_id"]: (_d(r["d"]), _d(r["c"]))
        for r in lines.values("account_id").annotate(d=Sum("debit"), c=Sum("credit"))
    }


def _signed(acct, debits, credits):
    return debits - credits if acct.type in DEBIT_NORMAL else credits - debits


def _accounts():
    return list(Account.objects.order_by("code"))


# ── Trial balance ─────────────────────────────────────────────────────────────

def trial_balance(lines, as_of):
    bal = _balances(lines.filter(entry__date__lte=as_of))
    rows, total_dr, total_cr = [], ZERO, ZERO
    for a in _accounts():
        d, c = bal.get(a.id, (ZERO, ZERO))
        net = d - c
        if net == 0:
            continue
        dr, cr = (net, ZERO) if net > 0 else (ZERO, -net)
        total_dr += dr
        total_cr += cr
        rows.append({"code": a.code, "name": a.name, "type": a.type, "debit": dr, "credit": cr})
    return {"as_of": as_of, "rows": rows, "total_debit": total_dr, "total_credit": total_cr,
            "balanced": total_dr == total_cr}


# ── Balance sheet ─────────────────────────────────────────────────────────────

def balance_sheet(lines, as_of):
    bal = _balances(lines.filter(entry__date__lte=as_of))
    sections = {t: [] for t in TYPE_ORDER}
    for a in _accounts():
        d, c = bal.get(a.id, (ZERO, ZERO))
        amount = _signed(a, d, c)
        if amount != 0:
            sections[a.type].append({"code": a.code, "name": a.name, "amount": amount})

    total = {t: sum((r["amount"] for r in rows), ZERO) for t, rows in sections.items()}
    earnings = total[Account.Type.INCOME] - total[Account.Type.EXPENSE]
    equity_rows = sections[Account.Type.EQUITY] + (
        [{"code": "", "name": "Current earnings (income − expenses to date)", "amount": earnings}] if earnings else []
    )
    total_equity = total[Account.Type.EQUITY] + earnings
    return {
        "as_of": as_of,
        "sections": [
            {"title": "Assets", "rows": sections[Account.Type.ASSET], "total": total[Account.Type.ASSET]},
            {"title": "Liabilities", "rows": sections[Account.Type.LIABILITY], "total": total[Account.Type.LIABILITY]},
            {"title": "Equity", "rows": equity_rows, "total": total_equity},
        ],
        "total_assets": total[Account.Type.ASSET],
        "total_liabilities_and_equity": total[Account.Type.LIABILITY] + total_equity,
        "balanced": total[Account.Type.ASSET] == total[Account.Type.LIABILITY] + total_equity,
    }


# ── Income statement (profit & loss) ──────────────────────────────────────────

def income_statement(lines, start, end):
    bal = _balances(lines.filter(entry__date__gte=start, entry__date__lte=end))
    income, expenses = [], []
    for a in _accounts():
        if a.type not in (Account.Type.INCOME, Account.Type.EXPENSE):
            continue
        d, c = bal.get(a.id, (ZERO, ZERO))
        amount = _signed(a, d, c)
        if amount != 0:
            (income if a.type == Account.Type.INCOME else expenses).append(
                {"code": a.code, "name": a.name, "amount": amount})
    total_income = sum((r["amount"] for r in income), ZERO)
    total_expenses = sum((r["amount"] for r in expenses), ZERO)
    return {
        "start": start, "end": end,
        "sections": [
            {"title": "Income", "rows": income, "total": total_income},
            {"title": "Expenses", "rows": expenses, "total": total_expenses},
        ],
        "net_profit": total_income - total_expenses,
    }


# ── Cash flow (direct method) ─────────────────────────────────────────────────

INCOME_LABEL = {"4010": "Interest received", "4020": "Fees received", "4040": "Penalties received"}


def _cash_flow_line(acct, is_debit):
    """(section, line label) for the non-cash side of a cash movement."""
    if acct.code == "1210":
        return "Operating", "Principal repaid by borrowers" if not is_debit else "Loans disbursed"
    if acct.type == Account.Type.INCOME:
        return "Operating", INCOME_LABEL.get(acct.code, f"{acct.name} received")
    if acct.type == Account.Type.EXPENSE:
        return "Operating", f"Paid: {acct.name}"
    if acct.code in ("2010", "2020"):
        return "Operating", acct.name
    if acct.type in (Account.Type.EQUITY, Account.Type.LIABILITY):
        return "Financing", acct.name
    return "Investing", acct.name


def cash_flow(lines, start, end, monthly=False):
    """
    Cash in/out of every cash account (is_cash), attributed to what it was
    for — the non-cash lines of the same journal entries. Transfers between
    cash accounts net to zero and don't appear.
    """
    accounts = {a.id: a for a in _accounts()}
    cash_ids = [a.id for a in accounts.values() if a.is_cash]

    in_range = lines.filter(entry__date__gte=start, entry__date__lte=end)
    cash_entries = in_range.filter(account_id__in=cash_ids).values("entry_id")
    counterpart = in_range.filter(entry_id__in=cash_entries).exclude(account_id__in=cash_ids)

    def period_of(d):
        return d.strftime("%b %Y") if monthly else "Total"

    if monthly:
        periods, cursor = [], date(start.year, start.month, 1)
        while cursor <= end:
            periods.append(period_of(cursor))
            cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
    else:
        periods = ["Total"]

    grid = defaultdict(lambda: defaultdict(lambda: ZERO))   # (section, label) → period → amount
    rows = counterpart.annotate(m=TruncMonth("entry__date")).values("account_id", "m").annotate(
        d=Sum("debit"), c=Sum("credit"))
    for r in rows:
        acct = accounts[r["account_id"]]
        period = period_of(r["m"])
        # Cash effect of a counterpart line = its credit − debit (credit to income ⇒ cash in).
        for is_debit, amount in ((True, -_d(r["d"])), (False, _d(r["c"]))):
            if amount:
                grid[_cash_flow_line(acct, is_debit)][period] += amount

    opening = _d(lines.filter(entry__date__lt=start, account_id__in=cash_ids).aggregate(
        b=Sum("debit"))["b"]) - _d(lines.filter(entry__date__lt=start, account_id__in=cash_ids).aggregate(
        b=Sum("credit"))["b"])

    sections = []
    net_by_period = defaultdict(lambda: ZERO)
    for title in ("Operating", "Investing", "Financing"):
        sec_rows = []
        for (section, label), by_period in sorted(grid.items(), key=lambda kv: kv[0][1]):
            if section != title:
                continue
            amounts = [by_period.get(p, ZERO) for p in periods]
            sec_rows.append({"name": label, "amounts": amounts, "total": sum(amounts, ZERO)})
        if not sec_rows:
            continue
        totals = [sum((r["amounts"][i] for r in sec_rows), ZERO) for i in range(len(periods))]
        for i, p in enumerate(periods):
            net_by_period[p] += totals[i]
        sections.append({"title": f"{title} activities", "rows": sec_rows, "totals": totals,
                         "total": sum(totals, ZERO)})

    opening_by_period, closing_by_period, running = [], [], opening
    for p in periods:
        opening_by_period.append(running)
        running += net_by_period[p]
        closing_by_period.append(running)
    return {
        "start": start, "end": end, "periods": periods, "sections": sections,
        "net_change": [net_by_period[p] for p in periods],
        "opening_cash": opening_by_period, "closing_cash": closing_by_period,
    }


# ── Account ledger & journal ──────────────────────────────────────────────────

def account_ledger(lines, account, start, end, limit=2000):
    before = _balances(lines.filter(account=account, entry__date__lt=start)).get(account.id, (ZERO, ZERO))
    running = _signed(account, *before)
    opening = running
    qs = (lines.filter(account=account, entry__date__gte=start, entry__date__lte=end)
          .select_related("entry", "loan", "member__tenant_user").order_by("entry__date", "entry_id", "id"))
    rows = []
    for l in qs[:limit]:
        running += _signed(account, l.debit, l.credit)
        rows.append({
            "date": l.entry.date, "entry_id": l.entry_id, "memo": l.memo or l.entry.memo,
            "reference": l.entry.reference, "loan_ref": l.loan.application_ref if l.loan_id else "",
            "member": l.member.full_name if l.member_id else "",
            "debit": l.debit, "credit": l.credit, "balance": running,
        })
    return {"account": {"code": account.code, "name": account.name, "type": account.type},
            "start": start, "end": end, "opening_balance": opening, "closing_balance": running,
            "rows": rows, "truncated": qs.count() > limit}


def journal(lines, start, end, source_type=None, limit=500):
    entry_ids = lines.filter(entry__date__gte=start, entry__date__lte=end)
    if source_type:
        entry_ids = entry_ids.filter(entry__source_type=source_type)
    entry_ids = entry_ids.values("entry_id").distinct()
    entries = (JournalEntry.objects.filter(id__in=entry_ids).order_by("-date", "-id")
               .prefetch_related("lines__account", "lines__loan"))
    out = []
    for e in entries[:limit]:
        out.append({
            "id": e.id, "date": e.date, "memo": e.memo, "reference": e.reference, "source_type": e.source_type,
            "is_reversed": e.is_reversed, "reversal_of": e.reversal_of_id,
            "lines": [{"code": l.account.code, "account": l.account.name, "debit": l.debit, "credit": l.credit,
                       "memo": l.memo, "loan_ref": l.loan.application_ref if l.loan_id else ""}
                      for l in e.lines.all()],
        })
    return {"start": start, "end": end, "entries": out, "truncated": entries.count() > limit}


def chart_of_accounts(lines, as_of):
    bal = _balances(lines.filter(entry__date__lte=as_of))
    return [{"code": a.code, "name": a.name, "type": a.type, "is_system": a.is_system, "is_cash": a.is_cash,
             "is_active": a.is_active,
             "description": a.description, "balance": _signed(a, *bal.get(a.id, (ZERO, ZERO)))}
            for a in _accounts()]
