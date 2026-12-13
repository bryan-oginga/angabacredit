"""
Money available to lend, from the books (finance.models.accounting).

    available = balance of every cash account (cash, bank, M-Pesa, Kopo Kopo…)
                − loans already on their way out (DISBURSING: an M-Pesa / bank /
                  Kopo Kopo payout only reaches the books when it's confirmed)

Used by LoanDisbursementService when the organisation switches on
Settings → Loan Rules → "Only lend available funds"
(GovernanceSettings.limit_disbursement_to_funds). Capital goes in under
Accounting → Cash & Bank Accounts → Capital in; repayments, interest and fees
add to these balances as they post.
"""
from decimal import Decimal

from django.db.models import Sum

ZERO = Decimal("0.00")


def cash_balance() -> Decimal:
    """Sum of all cash-type account balances (debits − credits) in the journal."""
    from finance.models.accounting import JournalLine
    totals = JournalLine.objects.filter(account__is_cash=True).aggregate(d=Sum("debit"), c=Sum("credit"))
    return (Decimal(str(totals["d"] or 0)) - Decimal(str(totals["c"] or 0))).quantize(Decimal("0.01"))


def in_flight(exclude_pk=None) -> Decimal:
    """Net payouts of loans being disbursed but not yet in the books."""
    from loans.models.loan_application import LoanApplication
    qs = LoanApplication.objects.filter(loan_status=LoanApplication.LoanStatus.DISBURSING)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return sum((loan.disbursement_amount or ZERO for loan in qs), ZERO)


def available_funds(exclude_pk=None) -> dict:
    cash = cash_balance()
    pending = in_flight(exclude_pk)
    return {"cash_balance": cash, "in_flight": pending, "available": cash - pending}
