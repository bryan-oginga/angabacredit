"""
Income from outside lending (expenses.models.OtherIncome) in the books.

Each income category gets its own income account (codes 4100-4899, created
on first use), so insurance commission, brokerage fees etc. are separate
lines on the P&L. An income is posted as soon as it's recorded:

    Dr  M-Pesa / Bank / Cash        amount
    Cr  <category's income account> amount

Edits re-post (reverse + post); deletes reverse. No-ops while the tenant's
accounting is off — the record still shows on the Other income page.
"""
from finance.services import accounting_service as acc

INCOME_CODE_RANGE = (4100, 4900)
CASH_CODES = {"MPESA": acc.MPESA, "BANK": acc.BANK, "CASH": acc.CASH}
SOURCE = "other_income"


def income_account(category):
    from finance.models import Account
    if category.account_id:
        return category.account
    used = set(Account.objects.filter(code__regex=r"^\d+$").values_list("code", flat=True))
    code = next(str(c) for c in range(*INCOME_CODE_RANGE) if str(c) not in used)
    account = Account.objects.create(code=code, name=category.name[:120], type=Account.Type.INCOME,
                                     description="Other income category")
    category.account = account
    category.save(update_fields=["account"])
    return account


def _cash_code(income):
    """Where the money is: Suspense for an unmatched payment (booked there when it
    arrived), the KopoKopo account for a KopoKopo paybill payment, else where it was received."""
    if income.suspense_item_id:
        return acc.SUSPENSE
    c2b = income.c2b_transaction if income.c2b_transaction_id else None
    if c2b is not None and getattr(c2b, "provider", "") == "kopokopo":
        return acc.kopokopo_account_code()
    return CASH_CODES.get(income.received_into, acc.MPESA)


def _post(income):
    member = income.member if income.member_id else None
    return acc.post(
        date=income.received_on, memo=f"Other income: {income.category.name}"[:255],
        reference=income.reference or "",
        lines=[{"account": _cash_code(income), "debit": income.amount, **({"member": member} if member else {})},
               {"account": income_account(income.category), "credit": income.amount,
                "memo": (income.description or "")[:255], **({"member": member} if member else {})}],
        source_type=SOURCE, source_id=income.pk, branch_id=income.branch_id,
    )


def saved(income):
    """Created or edited: (re)post it."""
    if not acc.is_enabled():
        return

    def repost():
        acc.reverse_source(SOURCE, income.pk, memo="Other income edited")
        return _post(income)
    acc._guarded(SOURCE, income.pk, repost)


def deleted(income_id):
    if acc.is_enabled():
        acc._guarded(SOURCE, income_id, acc.reverse_source, SOURCE, income_id, "Other income deleted")
