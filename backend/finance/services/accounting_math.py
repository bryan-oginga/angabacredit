"""
Pure money math for double-entry posting — no Django imports, so it can be
unit-tested in isolation and reasoned about on its own.

Vocabulary
  components  principal / interest / fee of one installment's amount_due.
              Penalty is separate: it lives in the installment's own
              penalty_amount and is always collected first.
  waterfall   how a paid amount is attributed inside one installment, in
              ALLOCATION_ORDER (Loandisk's default: penalty → fee → interest →
              principal).

The posting rule built on these: the split of a repayment is
    target(after this payment) − already posted
so it is self-correcting and never double-counts, however many payment
channels touched the loan.
"""
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
ALLOCATION_ORDER = ("penalty", "fee", "interest", "principal")
COMPONENTS = ("principal", "interest", "fee")


def q(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def split_installments(principal, interest, amounts, interest_weights=None):
    """
    Split each installment's amount_due into (principal, interest, fee).

    principal/interest: the loan's totals. Whatever the installments sum to
    beyond principal + interest is fees (FULL-disbursement products fold fees
    into repayment). If they sum to less (a discount was applied), interest
    is reduced first, then principal.

    interest_weights: optional per-installment interest pattern (reducing
    balance: interest falls each period); otherwise interest and fees are
    spread in proportion to each installment's amount. The last installment
    absorbs rounding so every column sums exactly.

    Returns a list of dicts {"principal", "interest", "fee"}, one per amount.
    """
    amounts = [q(a) for a in amounts]
    n = len(amounts)
    if n == 0:
        return []
    total = sum(amounts, ZERO)
    principal, interest = q(principal), q(interest)
    excess = principal + interest - total
    if excess > 0:
        cut = min(excess, interest)
        interest -= cut
        principal -= excess - cut
    fees = total - principal - interest

    def spread(amount_total, weights):
        weight_sum = sum(weights, ZERO)
        if weight_sum <= 0:
            weights, weight_sum = amounts, total
        out, used = [], ZERO
        for i, w in enumerate(weights):
            share = amount_total - used if i == n - 1 else q(amount_total * w / weight_sum) if weight_sum else ZERO
            out.append(share)
            used += share
        return out

    weights = [q(w) for w in interest_weights] if interest_weights and len(interest_weights) == n else amounts
    rows = []
    for a, i_part, f_part in zip(amounts, spread(interest, weights), spread(fees, amounts)):
        rows.append({"principal": a - i_part - f_part, "interest": i_part, "fee": f_part})

    if any(v < 0 for r in rows for v in r.values()):
        # A skewed weight pattern pushed a component negative — plain
        # proportional spreading can't, so fall back to it.
        return split_installments(principal, interest, amounts)
    return rows


def normalized_dues(amount_due, penalty, components):
    """
    Dues of one installment in ALLOCATION_ORDER, with the stored components
    reconciled to its current amount_due (an early-repayment discount lowers
    amount_due after the split was stored: interest absorbs it first).
    """
    amount_due = q(amount_due)
    comp = {k: q(components.get(k)) for k in COMPONENTS}
    diff = amount_due - sum(comp.values(), ZERO)
    if diff > 0:
        comp["principal"] += diff
    for key in ("interest", "fee", "principal"):
        if diff >= 0:
            break
        cut = min(-diff, comp[key])
        comp[key] -= cut
        diff += cut
    return {"penalty": q(penalty), **comp}


def waterfall(paid, dues):
    """Attribute `paid` across dues in ALLOCATION_ORDER. Anything beyond the dues is 'excess'."""
    remaining = q(paid)
    out = {}
    for key in ALLOCATION_ORDER:
        take = min(remaining, dues[key]) if remaining > 0 else ZERO
        out[key] = take
        remaining -= take
    out["excess"] = remaining if remaining > 0 else ZERO
    return out


def paid_components(rows):
    """
    rows: iterable of dicts {amount_due, penalty, components, paid}.
    Returns the loan-level total paid per component (+ 'excess').
    """
    total = {k: ZERO for k in (*ALLOCATION_ORDER, "excess")}
    for r in rows:
        for k, v in waterfall(r["paid"], normalized_dues(r["amount_due"], r["penalty"], r["components"])).items():
            total[k] += v
    return total


def allocate(row_totals, paid, amount):
    """
    Mirror of LoanScheduleService.allocate_payment for simulation: fill
    installments in order (row_totals = amount_due + penalty, already sorted by
    due date), each up to its total. Returns (new_paid_list, overpayment).
    """
    paid = list(paid)
    remaining = q(amount)
    for i, total in enumerate(row_totals):
        if remaining <= 0:
            break
        room = q(total) - paid[i]
        if room <= 0:
            continue
        take = min(room, remaining)
        paid[i] += take
        remaining -= take
    return paid, remaining
