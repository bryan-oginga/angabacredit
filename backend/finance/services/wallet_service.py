# finance/services/wallet_service.py
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import logging
from typing import Optional

from django.db import transaction, IntegrityError
from django.utils import timezone

from finance.models.general_ledger import GeneralLedger
from finance.services.general_ledger_service import GeneralLedgerService
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("finance.wallet_service")


def _q(amount) -> Decimal:
    """Coerce to Decimal rounded to 2dp. Uses str() to avoid float precision issues."""
    if amount is None:
        return Decimal("0.00")
    try:
        return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"Invalid monetary amount: {amount!r}") from exc


class WalletService:
    """
    Single point of authority for all WalletLedgerEntry writes.
    All writes happen inside transaction.atomic() with the account row locked.
    Idempotent: duplicate mpesa_receipt is silently skipped.
    """

    @staticmethod
    def credit_wallet(
        account,
        amount,
        description: Optional[str] = None,
        c2b_transaction=None,
        mpesa_receipt: Optional[str] = None,
    ):
        """
        Credit a member's wallet — typically a loan-overpayment amount with
        nowhere else to go. Creates a ledger entry and updates the cached
        balance on the account.

        Idempotent: if mpesa_receipt already exists in WalletLedgerEntry, skips silently.
        Raises ValueError for invalid amounts.
        """
        from finance.models.member_wallet import MemberWalletAccount, WalletLedgerEntry

        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Credit amount must be positive.")

        with transaction.atomic():
            # Lock account row — prevents concurrent credits corrupting balance
            account = MemberWalletAccount.objects.select_for_update().get(pk=account.pk)

            # Idempotency: skip if receipt already recorded
            if mpesa_receipt and WalletLedgerEntry.objects.filter(
                mpesa_receipt=mpesa_receipt
            ).exists():
                logger.warning(
                    "[Wallet] Duplicate credit skipped | receipt=%s | account=%s",
                    mpesa_receipt, account.pk,
                )
                return None

            balance_before = _q(account.balance or Decimal("0.00"))
            balance_after  = _q(balance_before + amount)

            # Update account balances
            account.balance       = balance_after
            account.total_credits = _q((account.total_credits or Decimal("0.00")) + amount)
            account.save(update_fields=["balance", "total_credits", "updated_at"])

            # Create ledger entry
            try:
                entry = WalletLedgerEntry.objects.create(
                    account=account,
                    transaction_type="CREDIT",
                    amount=amount,
                    balance_before=balance_before,
                    balance_after=balance_after,
                    description=description or "Wallet credit",
                    c2b_transaction=c2b_transaction,
                    mpesa_receipt=mpesa_receipt,
                    transaction_date=timezone.now(),
                )
            except IntegrityError:
                logger.warning(
                    "[Wallet] DB unique constraint hit for receipt=%s — already recorded",
                    mpesa_receipt,
                )
                return None

            GeneralLedgerService.record_wallet_transaction(
                member=account.member,
                amount=amount,
                transaction_type=GeneralLedger.TransactionType.WALLET_CREDIT,
                balance_before=balance_before,
                balance_after=balance_after,
                c2b_transaction=c2b_transaction,
                mpesa_receipt=mpesa_receipt,
                description=description or "Wallet credit",
                ledger_origin="wallet_credit",
                transaction_date=entry.transaction_date,
            )

            logger.info(
                "[Wallet] Credit recorded | account=%s | amount=KES %s | "
                "balance %s → %s | receipt=%s",
                account.pk, amount, balance_before, balance_after, mpesa_receipt,
            )

            return entry

    @staticmethod
    def debit_wallet(
        account,
        amount,
        description: Optional[str] = None,
        reference: Optional[str] = None,
    ):
        """
        Debit a member's wallet — used when staff pay out an accumulated
        credit by other means (cash/M-Pesa B2C) and need to zero it out.
        Raises ValueError if amount exceeds available balance.
        """
        from finance.models.member_wallet import MemberWalletAccount, WalletLedgerEntry

        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Debit amount must be positive.")

        with transaction.atomic():
            account = MemberWalletAccount.objects.select_for_update().get(pk=account.pk)

            balance_before = _q(account.balance or Decimal("0.00"))

            if amount > balance_before:
                raise ValueError(
                    f"Insufficient balance: {_cur()} {balance_before} available, "
                    f"{_cur()} {amount} requested."
                )

            balance_after = _q(balance_before - amount)

            account.balance      = balance_after
            account.total_debits = _q((account.total_debits or Decimal("0.00")) + amount)
            account.save(update_fields=["balance", "total_debits", "updated_at"])

            entry = WalletLedgerEntry.objects.create(
                account=account,
                transaction_type="DEBIT",
                amount=amount,
                balance_before=balance_before,
                balance_after=balance_after,
                description=description or "Wallet debit",
                reference=reference,
                transaction_date=timezone.now(),
            )

            GeneralLedgerService.record_wallet_transaction(
                member=account.member,
                amount=amount,
                transaction_type=GeneralLedger.TransactionType.WALLET_DEBIT,
                balance_before=balance_before,
                balance_after=balance_after,
                description=description or "Wallet debit",
                reference=reference,
                ledger_origin="wallet_debit",
                transaction_date=entry.transaction_date,
            )

            logger.info(
                "[Wallet] Debit recorded | account=%s | amount=KES %s | "
                "balance %s → %s",
                account.pk, amount, balance_before, balance_after,
            )

            return entry
