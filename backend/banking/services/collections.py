"""
Money in from any bank: one path for every provider.

    record_incoming(connection, payment)
      1. store a BankTransaction — unique per (connection, bank reference), so a
         notification the bank sends twice is recorded once
      2. failed / not in the lender's currency / collections off → kept, nothing posted
      3. the reference (part after '#') names an open loan, or the national ID
         of a client with one → posted as a repayment, exactly like the M-Pesa
         paybill (schedule, spill-over, wallet, ledger, receipt SMS, partner
         webhook; the books use this connection's bank account)
      4. otherwise → a BANK Suspense item for Reconciliation
"""
import logging
from decimal import Decimal

from django.db import IntegrityError, transaction

from banking.models import BankTransaction
from banking.services.references import loan_for_reference, parse_reference

logger = logging.getLogger("banking.collections")


def tenant_currency():
    from settings.utils import tenant_currency_code
    return tenant_currency_code()

ZERO = Decimal("0.00")
OPEN = ("Disbursed", "Active")


def record_incoming(connection, payment):
    """Returns (BankTransaction, created). Never posts the same bank reference twice."""
    reference = parse_reference(payment.account_reference)
    try:
        with transaction.atomic():
            txn, created = BankTransaction.objects.get_or_create(
                connection=connection,
                bank_reference=payment.bank_reference[:64],
                defaults={
                    "secondary_reference": (payment.secondary_reference or "")[:64],
                    "amount": payment.amount,
                    "currency": (payment.currency or tenant_currency())[:3],
                    "received_at": payment.received_at,
                    "account_reference": (payment.account_reference or "")[:100],
                    "parsed_reference": reference[:64],
                    "payer_name": (payment.payer_name or "")[:150],
                    "payer_phone": (payment.payer_phone or "")[:30],
                    "payment_mode": (payment.payment_mode or "")[:30],
                    "raw_payload": payment.raw or {},
                },
            )
    except IntegrityError:
        # A concurrent delivery of the same notification won the insert.
        return BankTransaction.objects.get(connection=connection, bank_reference=payment.bank_reference[:64]), False

    if not created:
        logger.info("[Bank] Duplicate notification %s on connection %s — ignored", txn.bank_reference, connection.pk)
        return txn, False

    from settings.utils import tenant_currency_code
    currency = tenant_currency_code()
    skip = None
    if not payment.successful:
        skip = "The bank reported this transaction as failed."
    elif txn.currency != currency:
        skip = f"Received in {txn.currency}; only {currency} payments are posted automatically."
    elif txn.amount <= ZERO:
        skip = "Zero or negative amount."
    elif not connection.collections_enabled or not connection.is_active:
        skip = "Collections are switched off for this bank account."
    if skip:
        _set(txn, BankTransaction.Status.IGNORED, note=skip)
        return txn, True

    # MINT#30111222#REPO → the client's Repossession account, not a loan.
    from finance.services.member_accounts import split_account_code
    base, account_type = split_account_code(reference)
    if account_type is not None:
        try:
            if post_to_account(txn, base, account_type):
                return txn, True
            txn.note = f"No single client matches '{base or '(blank)'}' for the {account_type.code} account."
        except Exception:
            logger.exception("[Bank] Posting %s to the %s account failed — sending to Suspense",
                             txn.bank_reference, account_type.code)
            txn.note = f"Matched the {account_type.code} account but posting failed; assign it from Reconciliation."
        from finance.services.reconciliation_service import record_unmatched_bank
        record_unmatched_bank(txn)
        _set(txn, BankTransaction.Status.SUSPENSE, note=txn.note)
        return txn, True

    loan = loan_for_reference(reference)
    if loan is not None:
        try:
            post_repayment(txn, loan)
            return txn, True
        except Exception:
            logger.exception("[Bank] Posting %s to loan %s failed — sending to Suspense", txn.bank_reference,
                             loan.application_ref)
            txn.note = f"Matched {loan.application_ref} but posting failed; assign it from Reconciliation."
    else:
        txn.note = f"No open loan for reference '{reference or '(blank)'}'."

    from finance.services.reconciliation_service import record_unmatched_bank
    record_unmatched_bank(txn)
    _set(txn, BankTransaction.Status.SUSPENSE, note=txn.note)
    return txn, True


def post_repayment(txn, loan):
    """Allocate a bank payment to a loan. Same sequence and lock order as the M-Pesa paybill callback."""
    from finance.services.general_ledger_service import GeneralLedgerService
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.services.repayment_allocation import spill_over
    from loans.services.repayment_schedule_service import LoanScheduleService

    connection = txn.connection
    with transaction.atomic():
        list(LoanRepaymentSchedule.objects.select_for_update().filter(loan=loan, is_paid=False))
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in OPEN:
            raise ValueError(f"Loan {loan.application_ref} is {loan.loan_status}")

        overpayment = LoanScheduleService.allocate_payment(loan=loan, amount=txn.amount)
        payer = txn.payer_name or txn.payer_phone or "client"
        description = f"{connection.display_name} repayment from {payer} ({txn.bank_reference})"
        spilled, overpayment = spill_over(
            loan, overpayment, description=description, ledger_origin=connection.ledger_origin,
            mpesa_receipt=txn.ledger_receipt, transaction_date=txn.received_at,
        )
        LoanScheduleService.credit_overpayment(
            loan=loan, overpayment=overpayment,
            description=f"Overpayment refund — loan {loan.application_ref}",
            mpesa_receipt=f"{txn.ledger_receipt[:42]}-overpay",
        )
        GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=txn.amount - spilled,
            mpesa_receipt=txn.ledger_receipt, description=description,
            ledger_origin=connection.ledger_origin, transaction_date=txn.received_at,
            reference=txn.bank_reference[:100],
        )
        txn.loan = loan
        txn.status = BankTransaction.Status.POSTED
        txn.note = ""
        txn.save(update_fields=["loan", "status", "note"])
    logger.info("[Bank] %s %s %s posted to %s", txn.bank_reference, txn.currency, txn.amount, loan.application_ref)
    return txn


def post_to_account(txn, reference, account_type):
    """Credit a bank payment to a client's account of `account_type`. False when no single client matches."""
    from finance.services import accounting_service as acct
    from finance.services.member_accounts import deposit, label
    from loans.services.repayment_allocation import member_for_payment

    member, _how = member_for_payment(reference, txn.payer_phone)
    if member is None:
        return False
    connection = txn.connection
    with transaction.atomic():
        payer = txn.payer_name or txn.payer_phone or "client"
        deposit(
            member, account_type, txn.amount, cash_account=acct.bank_account_code(connection),
            mpesa_receipt=txn.ledger_receipt, reference=txn.bank_reference[:100], when=txn.received_at,
            description=f"{connection.display_name} payment into {label(account_type)} from {payer} ({txn.bank_reference})",
        )
        _set(txn, BankTransaction.Status.POSTED, note=f"Paid into {member.full_name}'s {label(account_type)} account.")
    logger.info("[Bank] %s %s %s paid into member %s's %s account", txn.bank_reference, txn.currency, txn.amount, member.pk,
                account_type.code)
    return True


def _set(txn, status, note=""):
    txn.status = status
    txn.note = note
    txn.save(update_fields=["status", "note"])
