"""
Short in-app / push wording for the client-facing loan events in
dispatcher.MEMBER_IN_APP_EVENTS.

The SMS text is written for SMS ("Dear <name>, … by <Institution> Team",
paybill instructions) and gets cut off in the app's inbox. These one-liners
say the same thing in a phone notification's space. The disbursement line
also avoids "loan application … approved": the app never talks about
applications or approvals (Google Play — see home/legal_content.py).

Each builder gets the same `context` dict the SMS template gets. A missing
key falls back to the SMS text, so a caller that sends less context still
produces a notification.
"""
from decimal import Decimal, InvalidOperation


def _money(value) -> str:
    """'500.0' → 'KSh 500'; '26.5' → 'KSh 26.50' — in the tenant's own currency symbol."""
    from settings.utils import tenant_currency_symbol
    sym = tenant_currency_symbol()
    try:
        amount = Decimal(str(value).replace(",", ""))  # callers often pre-format "1,234.00"
    except (InvalidOperation, TypeError, ValueError):
        return f"{sym} {value}"
    return f"{sym} {amount:,.0f}" if amount == amount.to_integral() else f"{sym} {amount:,.2f}"


def _loan(ctx) -> str:
    ref = ctx.get("loan_ref")
    return f" for {ref}" if ref else ""


def _missed(ctx) -> str:
    count = int(ctx.get("missed_count") or 1)
    plural = "s" if count != 1 else ""
    return (f"You missed {count} payment{plural} on {ctx['loan_ref']}. "
            f"Arrears: {_money(ctx['arrears_amount'])}.")


_BUILDERS = {
    "loan_disbursement": lambda c: (
        f"{_money(c['disbursed_amount'])} sent{_loan(c)}. "
        f"Repay {_money(c['total_repayment'])} by {c['due_date']}."
    ),
    "loan_topup": lambda c: (
        f"Top-up: {_money(c['disbursed_amount'])} sent{_loan(c)}. "
        f"Repay {_money(c['total_repayment'])} by {c['due_date']}."
    ),
    "loan_repayment_received": lambda c: f"We received your payment of {_money(c['amount_paid'])}{_loan(c)}.",
    "loan_fully_repaid": lambda c: f"{c['loan_ref']} is fully paid. Thank you!",
    "loan_repayment_reminder": lambda c: f"{_money(c['amount_due'])} due on {c['due_date']}{_loan(c)}.",
    "loan_repayment_reminder_today": lambda c: f"{_money(c['amount_due'])} is due today{_loan(c)}.",
    "loan_missed_payment": _missed,
    "loan_overdue": lambda c: f"{c['loan_ref']} is overdue. Balance: {_money(c['outstanding_balance'])}.",
    "loan_penalty_applied": lambda c: f"A late fee of {_money(c['penalty_amount'])} was added{_loan(c)}.",
}


def in_app_message(event: str, context: dict, fallback: str) -> str:
    builder = _BUILDERS.get(event)
    if builder is None:
        return fallback
    try:
        return builder(context or {})
    except (KeyError, TypeError, ValueError):
        return fallback
