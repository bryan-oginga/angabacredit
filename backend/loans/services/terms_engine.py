"""
Loan terms engine — the one place a repayment schedule is worked out.

Pure Decimal math, no Django: given principal, rate, how the rate is quoted,
the interest method and the due dates, return every installment with its
principal / interest / fee split. The loan preview, the approved totals
(loan_yield), schedule creation and the accounting split all come from here,
so they can never disagree.

Methods
  flat                        interest on the original principal for every period
  reducing_equal_principal    same principal each installment, interest on the
                              falling balance (installments shrink)
  reducing_equal_installment  annuity: every installment the same amount, interest
                              on the falling balance (the usual bank method)
  interest_only               interest each period, all principal with the last

Rate periods
  loan        rate is for the whole loan (Lendpoint's original meaning)
  day/week/month/year         rate per that period, scaled to each installment's
                              period (month = 30 days, year = 365 days when the
                              installments are counted in days)

Fees folded into repayment (FULL-disbursement products) are passed as
`total` − principal − interest. Legacy compatibility: with rate_period="loan"
the flat and reducing_equal_principal methods reproduce the original
Lendpoint schedules to the cent (see loans/tests/test_terms_engine.py).
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from dateutil.relativedelta import relativedelta

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
HUNDRED = Decimal("100")

METHODS = ("flat", "reducing_equal_principal", "reducing_equal_installment", "interest_only")
RATE_PERIODS = ("loan", "day", "week", "month", "year")
PERIOD_DAYS = {"day": Decimal(1), "week": Decimal(7), "month": Decimal(30), "year": Decimal(365)}


def q(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Installment:
    number: int
    due_date: date
    principal: Decimal
    interest: Decimal
    fee: Decimal

    @property
    def amount(self) -> Decimal:
        return self.principal + self.interest + self.fee


# ── Dates ─────────────────────────────────────────────────────────────────────

def due_dates(start: date, n: int, *, cycle_days: int = 0, cycle_months: int = 0):
    """n due dates, one cycle apart, the first one cycle after start."""
    if cycle_months:
        return [start + relativedelta(months=cycle_months * i) for i in range(1, n + 1)]
    return [start + timedelta(days=cycle_days * i) for i in range(1, n + 1)]


# ── Rate per installment period (in %, not a fraction) ───────────────────────

def period_percent(rate, rate_period, n, *, cycle_days=0, cycle_months=0) -> Decimal:
    rate = Decimal(str(rate))
    if rate_period == "loan":
        return rate / Decimal(max(n, 1))
    if rate_period not in PERIOD_DAYS:
        raise ValueError(f"Unknown rate period {rate_period!r}")
    if cycle_months:
        if rate_period == "month":
            return rate * cycle_months
        if rate_period == "year":
            return rate * cycle_months / Decimal(12)
        return rate * Decimal(30 * cycle_months) / PERIOD_DAYS[rate_period]
    return rate * Decimal(cycle_days) / PERIOD_DAYS[rate_period]


def _flat_interest(principal, rate, rate_period, n, pct):
    if rate_period == "loan":
        return q(principal * Decimal(str(rate)) / HUNDRED)    # original formula, exactly
    return q(principal * pct * n / HUNDRED)


# ── Schedule ──────────────────────────────────────────────────────────────────

def build_schedule(*, principal, rate, rate_period="loan", method="flat", dates, cycle_days=0, cycle_months=0,
                   total=None, rounding=0):
    """
    principal, rate (%), rate_period, method, dates (one per installment),
    cycle_days / cycle_months: the installment period (scales a per-period rate).
    total: full amount to repay incl. fees folded into repayment; defaults to
    principal + interest. rounding: round installments up to a multiple of
    this (0 = off); the last installment absorbs the difference.
    """
    if method not in METHODS:
        raise ValueError(f"Unknown interest method {method!r}")
    n = len(dates)
    if n < 1:
        raise ValueError("A schedule needs at least one installment.")
    P = q(principal)
    cycle = {"cycle_days": cycle_days, "cycle_months": cycle_months}
    rows = getattr(_Builders, method)(P, rate, rate_period, n, dates, cycle)
    interest = sum((r.interest for r in rows), ZERO)
    T = q(total) if total is not None else P + interest
    fees = T - P - interest
    if method == "flat":
        # Equal installments of the whole total (the original Lendpoint rule):
        # split the total first, then derive principal from it.
        for row, amount, i_part, f_part in zip(rows, _split_even(T, n), _split_even(interest, n), _split_even(fees, n)):
            row.interest, row.fee, row.principal = i_part, f_part, amount - i_part - f_part
    else:
        _add_fees(rows, fees, last_only=(method == "reducing_equal_principal"))
    if rounding and Decimal(str(rounding)) > 0:
        _round_up(rows, Decimal(str(rounding)))
    return rows


def total_interest(**kwargs) -> Decimal:
    return sum((r.interest for r in build_schedule(**kwargs)), ZERO)


class _Builders:
    """Each returns rows with principal and interest set (fees added afterwards)."""


    @staticmethod
    def flat(P, rate, rate_period, n, dates, cycle):
        pct = period_percent(rate, rate_period, n, **cycle)
        interest = _flat_interest(P, rate, rate_period, n, pct)
        p_parts, i_parts = _split_even(P, n), _split_even(interest, n)
        return [Installment(i + 1, d, p_parts[i], i_parts[i], ZERO) for i, d in enumerate(dates)]

    @staticmethod
    def reducing_equal_principal(P, rate, rate_period, n, dates, cycle):
        pct = period_percent(rate, rate_period, n, **cycle)
        each = q(P / Decimal(n))
        rows, balance, used = [], P, ZERO
        for i, d in enumerate(dates, start=1):
            interest = q(balance * pct / HUNDRED)
            principal = P - used if i == n else each
            used += principal
            rows.append(Installment(i, d, principal, interest, ZERO))
            balance -= principal
        return rows

    @staticmethod
    def reducing_equal_installment(P, rate, rate_period, n, dates, cycle):
        r = period_percent(rate, rate_period, n, **cycle) / HUNDRED
        payment = P / Decimal(n) if r == 0 else P * r / (1 - (1 + r) ** -n)
        payment = q(payment)
        rows, balance = [], P
        for i, d in enumerate(dates, start=1):
            interest = q(balance * r)
            principal = balance if i == n else min(payment - interest, balance)
            rows.append(Installment(i, d, principal, interest, ZERO))
            balance -= principal
        return rows

    @staticmethod
    def interest_only(P, rate, rate_period, n, dates, cycle):
        pct = period_percent(rate, rate_period, n, **cycle)
        interest = q(P * pct / HUNDRED)
        return [Installment(i, d, P if i == n else ZERO, interest, ZERO) for i, d in enumerate(dates, start=1)]


def _split_even(amount, n):
    """amount split into n parts; the last absorbs rounding."""
    each = q(amount / Decimal(n))
    return [each] * (n - 1) + [amount - each * (n - 1)]


def _add_fees(rows, fees, last_only):
    if fees == 0:
        return
    if last_only:
        rows[-1].fee += fees
        return
    for row, part in zip(rows, _split_even(fees, len(rows))):
        row.fee += part


def place_fees(rows, placement, start):
    """
    Move the fees the builders spread over the installments to where the
    product wants them; the total repaid doesn't change.

      spread        as built (default)
      release_date  one fee-only row due on the release date, numbered first
                    (Loandisk's "charge fee on the released date")
      first / last  all of it on the first / last installment
    """
    fees = sum((r.fee for r in rows), ZERO)
    if placement in ("", None, "spread") or fees == 0 or not rows:
        return rows
    for r in rows:
        r.fee = ZERO
    if placement == "first":
        rows[0].fee = fees
        return rows
    if placement == "last":
        rows[-1].fee = fees
        return rows
    fee_row = Installment(number=1, due_date=start, principal=ZERO, interest=ZERO, fee=fees)
    fee_row.row_type = "fee"
    for r in rows:
        r.number += 1
    return [fee_row, *rows]


def spread_fee(rows, amount, rounding=0):
    """Add `amount` of fees evenly over the installments (not a release-date fee row)."""
    targets = [r for r in rows if getattr(r, "row_type", "") != "fee"] or rows
    for row, part in zip(targets, _split_even(q(amount), len(targets))):
        row.fee += part
    if rounding and Decimal(str(rounding)) > 0:
        _round_up(targets, Decimal(str(rounding)))


def _round_up(rows, step):
    """Round each installment but the last up to a multiple of `step`, paying principal down faster."""
    if len(rows) < 2:
        return
    extra_total = ZERO
    extras = []
    for row in rows[:-1]:
        target = (row.amount / step).to_integral_value(rounding=ROUND_CEILING) * step
        extras.append(target - row.amount)
        extra_total += target - row.amount
    if rows[-1].principal - extra_total < 0:
        return  # rounding would overpay the loan — leave the schedule as it is
    for row, extra in zip(rows[:-1], extras):
        row.principal += extra
    rows[-1].principal -= extra_total


# Lump-sum loans have one installment: its "period" is the whole term, which
# the dates alone can't tell. Callers pass the term explicitly via this helper.
def lump_sum_schedule(*, principal, rate, rate_period, method, start, due, total=None, term_months=0):
    """One installment due on `due`; a per-period rate is scaled to the term (start → due)."""
    P = q(principal)
    if rate_period == "loan":
        pct = Decimal(str(rate))
    else:
        cycle = {"cycle_months": term_months} if term_months else {"cycle_days": (due - start).days}
        pct = period_percent(rate, rate_period, 1, **cycle)
    interest = q(P * pct / HUNDRED) if rate_period != "loan" else q(P * Decimal(str(rate)) / HUNDRED)
    row = Installment(1, due, P, interest, ZERO)
    fees = (q(total) if total is not None else P + interest) - P - interest
    row.fee += fees
    return [row]
