"""
Member accounts — money held for a client outside their loans.

Every member has a "Client balance" (MemberWalletAccount with no type: loan
overpayments land there) and, on demand, one account per MemberAccountType the
organisation sets up (e.g. Repossession / REPO).

Paybill routing: a client pays into a typed account by putting the type's code
after a '#' in the account number — 30111222#REPO. The part before the '#' is
matched to a member exactly like a loan repayment (national ID, membership
number, phone; see loans.services.repayment_allocation.member_for_payment).
Without a known code the payment goes to their loan as before.

    split_account_code("30111222#REPO") → ("30111222", <Repossession>)
    account_for(member, account_type)   → their account (created if missing)
    deposit(...)                        → credit the account + book it
"""
import logging
from decimal import Decimal

from django.db import IntegrityError, transaction

from finance.models.member_wallet import MemberAccountType, MemberWalletAccount

logger = logging.getLogger("finance.member_accounts")

DEFAULT_LABEL = "Client balance"


def label(account_type):
    return account_type.name if account_type is not None else DEFAULT_LABEL


def split_account_code(reference):
    """
    (reference without the code, MemberAccountType) when what the payer typed
    ends in '#<code>' of an active account type; otherwise (reference, None).
    Case and spaces don't matter.
    """
    text = (reference or "").strip()
    if "#" not in text:
        return text, None
    head, _, tail = text.rpartition("#")
    code = "".join(tail.split()).upper()
    if not code:
        return text, None
    account_type = MemberAccountType.objects.filter(code__iexact=code, is_active=True).first()
    if account_type is None:
        return text, None
    return head.strip(), account_type


def account_for(member, account_type=None):
    """The member's account of this type (None = Client balance), created if missing."""
    qs = MemberWalletAccount.objects.filter(member=member)
    qs = qs.filter(account_type=account_type) if account_type is not None else qs.filter(account_type__isnull=True)
    wallet = qs.order_by("pk").first()
    if wallet is not None:
        return wallet
    number = member.membership_number if account_type is None else f"{member.membership_number}-{account_type.code}"
    try:
        with transaction.atomic():
            return MemberWalletAccount.objects.create(member=member, account_type=account_type,
                                                      account_number=number[:20])
    except IntegrityError:
        # A concurrent request created it (or the number is taken) — use what's there.
        wallet = qs.order_by("pk").first()
        if wallet is not None:
            return wallet
        return MemberWalletAccount.objects.create(member=member, account_type=account_type,
                                                  account_number=f"{number[:12]}-{member.pk}"[:20])


def deposit(member, account_type, amount, *, cash_account, description, mpesa_receipt=None,
            c2b_transaction=None, reference="", when=None):
    """
    Money paid in for a member's account (paybill / bank): credit the account
    and book Dr cash / Cr the account type's liability. Returns the
    WalletLedgerEntry, or None if this receipt was already recorded.
    """
    from finance.services import accounting_service as acct
    from finance.services.wallet_service import WalletService

    amount = Decimal(str(amount))
    wallet = account_for(member, account_type)
    entry = WalletService.credit_wallet(
        account=wallet, amount=amount, description=description,
        c2b_transaction=c2b_transaction, mpesa_receipt=mpesa_receipt,
    )
    if entry is None:
        return None
    if acct.is_enabled():
        date = acct._local_date(when) if when else acct._today()
        acct._guarded("account_deposit", entry.pk, lambda: acct.post(
            date=date, memo=f"Paid into {label(account_type)} account", source_type="account_deposit",
            source_id=entry.pk, reference=(mpesa_receipt or reference or "")[:100],
            lines=[{"account": cash_account, "debit": amount, "member": member},
                   {"account": acct.member_account_code(account_type), "credit": amount, "member": member,
                    "memo": description}],
        ))
    logger.info("[Accounts] KES %s paid into %s's %s account (%s)", amount, member.pk, label(account_type),
                mpesa_receipt or reference)
    return entry
