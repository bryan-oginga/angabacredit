# loans/services/interest_calculator.py
"""
Shared interest math.

Used by LoanApplication._calculate_loan_details() (total loan_yield),
LoanApprovalService.create_repayment_schedule() (per-installment split), and
the loan calculator preview endpoint — one implementation, three callers, so
the application preview, the approved totals, and the generated repayment
schedule can never disagree with each other.
"""
from decimal import Decimal, ROUND_HALF_UP

_CENTS = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value)).quantize(_CENTS, rounding=ROUND_HALF_UP)


def simple_yield(principal: Decimal, rate: Decimal) -> Decimal:
    """Flat interest for the full loan term: principal * rate / 100, charged once."""
    return _d((Decimal(str(principal)) * Decimal(str(rate))) / Decimal("100"))


def reducing_balance_installments(principal: Decimal, rate: Decimal, num_installments: int):
    """
    Straight-line reducing balance: equal principal per installment; interest
    for each period is recalculated on the balance remaining at the START of
    that period, using rate/num_installments as the per-period rate.

    Returns a list of (principal_component, interest_component) Decimal
    2-tuples, one per installment, in order. The last installment absorbs any
    rounding remainder on the principal component so the components sum
    exactly to `principal`.

    num_installments=1 (bullet loans) reduces to the same interest amount as
    simple_yield() — there's only one period, so nothing "declines" within it.
    """
    num_installments = max(int(num_installments), 1)
    principal = _d(principal)
    rate      = Decimal(str(rate))

    period_rate          = rate / Decimal(num_installments)
    principal_component  = (principal / Decimal(num_installments)).quantize(_CENTS, rounding=ROUND_HALF_UP)

    balance              = principal
    accumulated_principal = Decimal("0.00")
    rows = []
    for i in range(1, num_installments + 1):
        interest_component = _d((balance * period_rate) / Decimal("100"))
        if i == num_installments:
            p_component = principal - accumulated_principal
        else:
            p_component = principal_component
            accumulated_principal += p_component
        rows.append((p_component, interest_component))
        balance -= p_component
    return rows


def reducing_balance_yield(principal: Decimal, rate: Decimal, num_installments: int) -> Decimal:
    """Total interest (loan_yield) under reducing balance — sum of every period's interest component."""
    rows = reducing_balance_installments(principal, rate, num_installments)
    total = sum((interest for _, interest in rows), Decimal("0.00"))
    return _d(total)
