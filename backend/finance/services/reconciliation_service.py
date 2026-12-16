"""
Reconciliation — every money move on the Reconciliation screen.

    request_action(kind, ...)   validate, record the request, and run it now —
                                or leave it for a second business admin when
                                approval is on (ReconciliationSettings)
    approve(action, user) / reject(action, user)

Moves (each one atomic; the books follow when double-entry is on):

  allocate_to_loan     unmatched payment → a loan          Dr Suspense / Cr loan components
  allocate_to_wallet   unmatched payment → member balance  Dr Suspense / Cr Member Wallets
  refund_suspense      unmatched payment sent back          Dr Suspense / Cr M-Pesa|Bank|Cash
  suspense_to_capital  the owner's own money paid in       Dr Suspense / Cr Owner's Capital (business admin only)
  wallet_to_loan       member balance → any loan           Dr Member Wallets / Cr loan components
  wallet_to_wallet     member balance → another member     Dr Wallets (from) / Cr Wallets (to)
  wallet_refund        member balance paid out              Dr Member Wallets / Cr M-Pesa|Bank|Cash
  reverse_repayment    repayment off the wrong loan → Suspense, to be assigned again
  move_repayment       repayment → another of the client's loans
  repayment_to_account repayment → a member account   reversed into Suspense, then Dr Suspense / Cr account

"Member balance" means one of a member's accounts (finance/services/member_accounts.py):
their Client balance (overpayments; Member Wallets 2010) or an account type the
organisation set up, e.g. Repossession (its own liability account, 2101+). The
balance moves take from_account_type / to_account_type; empty = Client balance.

Unmatched money sits in Suspense (2020): an unmatched M-Pesa payment is booked
Dr M-Pesa / Cr Suspense when it arrives (or when first touched, if the books
were off then); a reversal reverses the repayment's journal and moves the cash
into Suspense. Both are the item's "suspense_in" entry.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from finance.models.general_ledger import GeneralLedger
from finance.models.member_wallet import MemberWalletAccount
from finance.models.reconciliation import ReconciliationAction, ReconciliationSettings, SuspenseItem
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("finance.reconciliation")

ZERO = Decimal("0.00")
Kind = ReconciliationAction.Kind
OPEN_LOAN_STATUSES = ("Disbursed", "Active")
REPAYMENT_TYPES = (GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT)
REFUND_METHODS = ("MPESA", "AIRTEL", "BANK", "CASH")
SUSPENSE_KINDS = (Kind.ALLOCATE_TO_LOAN, Kind.ALLOCATE_TO_WALLET, Kind.REFUND_SUSPENSE, Kind.SUSPENSE_TO_CAPITAL)
WALLET_OUT_KINDS = (Kind.WALLET_TO_LOAN, Kind.WALLET_TO_WALLET, Kind.WALLET_REFUND)
REPAYMENT_KINDS = (Kind.REVERSE_REPAYMENT, Kind.MOVE_REPAYMENT, Kind.REPAYMENT_TO_ACCOUNT)
# A C2B row younger than this may still be mid-callback; leave it alone.
SYNC_GRACE = timedelta(minutes=10)


class ReconciliationError(Exception):
    """A move that can't be made — the message is shown to the user."""


def _q(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


# ─────────────────────────────────────────────────────────────────────────────
# Unmatched M-Pesa payments → suspense items
# ─────────────────────────────────────────────────────────────────────────────

def _item_from_c2b(c2b):
    name = " ".join(p for p in (c2b.first_name, c2b.middle_name, c2b.last_name) if p).strip()
    item, created = SuspenseItem.objects.get_or_create(
        c2b_transaction=c2b,
        defaults={
            "source": SuspenseItem.Source.MPESA,
            "amount": _q(c2b.trans_amount),
            "received_at": c2b.trans_time or c2b.created_at,
            "receipt": c2b.trans_id or "",
            "payer_phone": c2b.msisdn or "",
            "payer_name": name[:150],
            "account_reference": (c2b.bill_ref_number or "")[:64],
        },
    )
    return item, created


def record_unmatched_c2b(c2b):
    """From the paybill callback: a payment we couldn't match. Never raises.
    None when it turned out to be an STK push's payment, already credited."""
    from integrations.services.stk_c2b_link import settle_before_unmatched
    try:
        with transaction.atomic():
            if settle_before_unmatched(c2b):
                return None
            item, created = _item_from_c2b(c2b)
            if created:
                _book_suspense_in(item)
        return item
    except Exception:
        logger.exception("[Reconciliation] Could not record unmatched payment %s", c2b.pk)
        return None


def record_unmatched_bank(txn):
    """From a bank notification (banking.services.collections): a payment we couldn't match. Never raises."""
    try:
        with transaction.atomic():
            item, created = SuspenseItem.objects.get_or_create(
                bank_transaction=txn,
                defaults={
                    "source": SuspenseItem.Source.BANK,
                    "amount": _q(txn.amount),
                    "received_at": txn.received_at,
                    "receipt": txn.bank_reference[:64],
                    "payer_phone": txn.payer_phone or "",
                    "payer_name": (txn.payer_name or "")[:150],
                    # The cleaned reference (part after '#') — what suggest_members matches on.
                    "account_reference": (txn.parsed_reference or txn.account_reference or "")[:64],
                    "resolution_note": txn.note or "",
                },
            )
            if created:
                _book_suspense_in(item)
        return item
    except Exception:
        logger.exception("[Reconciliation] Could not record unmatched bank payment %s", txn.pk)
        return None


def sync_unmatched_mpesa(since=None):
    """
    Pick up M-Pesa payments that never reached a ledger — from before this
    screen existed, or a callback that failed half-way. Idempotent.

    `since`: only payments received after it. The every-15-minutes task
    (finance.tasks.sync_unmatched_payments) passes the last few days, so a
    payment whose callback died still reaches the screen on its own; older
    ones are picked up when staff open Reconciliation, as before.
    """
    from finance.models.c2b_transactions import MpesaC2BTransaction
    from integrations.services.stk_c2b_link import settle_before_unmatched

    receipts_in_ledger = GeneralLedger.objects.filter(mpesa_receipt__isnull=False).values("mpesa_receipt")
    stray = (
        MpesaC2BTransaction.objects
        .filter(trans_amount__gt=0, created_at__lt=timezone.now() - SYNC_GRACE,
                ledger_entries__isnull=True, suspense_item__isnull=True)
        .exclude(trans_id__in=receipts_in_ledger)
        .distinct()
    )
    if since is not None:
        stray = stray.filter(created_at__gte=since)
    count = 0
    for c2b in stray:
        with transaction.atomic():
            if settle_before_unmatched(c2b):        # an STK push's payment, already credited
                continue
            _, created = _item_from_c2b(c2b)
            count += created
    return count


def suggest_members(item, limit=5):
    """Members this payment most likely belongs to, best first, with why."""
    from members.models import Member

    found = {}

    def add(qs, why):
        for m in qs.select_related("tenant_user")[:limit]:
            found.setdefault(m.pk, (m, why))

    ref = (item.account_reference or "").strip()
    # "30111222#REPO" → match on "30111222"; the account it was meant for is
    # shown separately (suggested_account_type).
    from finance.services.member_accounts import split_account_code
    ref = split_account_code(ref)[0]
    if ref:
        add(Member.objects.filter(Q(id_number__iexact=ref) | Q(membership_number__iexact=ref)), "Account number matches")
    from loans.services.repayment_allocation import members_by_msisdn, phone_from_reference
    nine = phone_from_reference(ref)
    if nine:
        add(Member.objects.filter(tenant_user__phone_number__endswith=nine), "Account number is their phone")
    payers = members_by_msisdn(item.payer_phone, limit=limit)
    if payers:
        add(Member.objects.filter(pk__in=[m.pk for m in payers]), "Same phone number")
    if ref and len(ref) >= 5:
        add(Member.objects.filter(id_number__icontains=ref[-5:]), "Similar ID number")
    names = [n for n in (item.payer_name or "").split() if len(n) >= 3]
    if len(names) >= 2:
        add(Member.objects.filter(tenant_user__first_name__iexact=names[0], tenant_user__last_name__iexact=names[-1]),
            "Same name")
    return list(found.values())[:limit]


# ─────────────────────────────────────────────────────────────────────────────
# Books (double-entry) — no-ops while accounting is off
# ─────────────────────────────────────────────────────────────────────────────

def _books_on():
    from finance.services.accounting_service import is_enabled
    return is_enabled()


def _post(source_type, source_id, memo, lines, date=None, reference="", created_by=None):
    from finance.services import accounting_service as acct
    if not _books_on():
        return None
    return acct._guarded(source_type, source_id, lambda: acct.post(
        date=date or acct._today(), memo=memo, lines=lines, source_type=source_type, source_id=source_id,
        reference=reference, created_by=created_by,
    ))


def _book_suspense_in(item):
    """Put the item's cash into Suspense in the books, once."""
    from finance.models.accounting import JournalEntry
    from finance.services import accounting_service as acct

    if not _books_on():
        return
    if JournalEntry.objects.filter(source_type="suspense_in", source_id=str(item.pk), reversal_of__isnull=True).exists():
        return
    date = acct._local_date(item.received_at)
    if item.source == SuspenseItem.Source.MPESA:
        c2b = item.c2b_transaction
        cash = acct.kopokopo_account_code() if c2b is not None and c2b.provider == "kopokopo" else acct.MPESA
    elif item.source == SuspenseItem.Source.BANK:
        cash = acct.bank_account_code(item.bank_transaction.connection)
    else:
        gl = item.reversed_entry
        acct._guarded("repayment", gl.pk, acct.reverse_source, "repayment", gl.pk,
                      f"Repayment reversed (reconciliation #{item.pk})")
        cash, date = acct.cash_account_for(gl), acct._today()
    member = item.original_member
    _post("suspense_in", item.pk, f"Into suspense: {item.get_source_display().lower()}",
          [{"account": cash, "debit": item.amount, "member": member},
           {"account": acct.SUSPENSE, "credit": item.amount, "member": member, "memo": item.receipt}],
          date=date, reference=item.receipt)


def _refund_account(method):
    from finance.services import accounting_service as acct
    return acct.METHOD_ACCOUNTS[method]


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def wallet_for(member, account_type=None):
    """The member's account of this type — None is their Client balance."""
    from finance.services.member_accounts import account_for
    return account_for(member, account_type)


def _account_label(account_type):
    from finance.services.member_accounts import label
    return label(account_type)


def _ledger_code(account_type):
    from finance.services import accounting_service as acct
    return acct.member_account_code(account_type)


def pending_wallet_out(member, exclude_action=None, account_type=None):
    qs = ReconciliationAction.objects.filter(
        status=ReconciliationAction.Status.PENDING, kind__in=WALLET_OUT_KINDS, from_member=member,
        from_account_type=account_type,
    )
    if exclude_action is not None:
        qs = qs.exclude(pk=exclude_action.pk)
    return qs.aggregate(t=Sum("amount"))["t"] or ZERO


def wallet_available(member, exclude_action=None, account_type=None):
    qs = MemberWalletAccount.objects.filter(member=member)
    qs = qs.filter(account_type=account_type) if account_type is not None else qs.filter(account_type__isnull=True)
    wallet = qs.order_by("pk").first()
    balance = _q(wallet.balance) if wallet else ZERO
    return balance - pending_wallet_out(member, exclude_action, account_type)


def _loan_open(loan):
    if loan is None or loan.loan_status not in OPEN_LOAN_STATUSES:
        raise ReconciliationError("Choose an active loan — this one isn't open for repayments.")


def _loan_due(loan):
    from loans.models.loan_application import BALANCE_REMAINING_EXPR
    rows = loan.repayment_schedule.filter(is_paid=False).annotate(left=BALANCE_REMAINING_EXPR)
    return _q(rows.aggregate(t=Sum("left"))["t"])


def _net_repaid(loan):
    agg = GeneralLedger.objects.filter(loan_application=loan).aggregate(
        paid=Sum("amount", filter=Q(entry_type=GeneralLedger.EntryType.CREDIT, transaction_type__in=REPAYMENT_TYPES)),
        reversed=Sum("amount", filter=Q(transaction_type=GeneralLedger.TransactionType.REVERSAL)),
    )
    return _q(agg["paid"]) - _q(agg["reversed"])


def _apply_to_loan(loan, amount, *, payment_date, ledger_origin, description, reference, c2b=None, when=None,
                   notify=True):
    """Same sequence as the paybill callback: schedule, overpayment, ledger.
    notify=False: no "payment received" SMS — the caller sends its own message."""
    from finance.services.general_ledger_service import GeneralLedgerService
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.services.repayment_schedule_service import LoanScheduleService

    list(LoanRepaymentSchedule.objects.select_for_update().filter(loan=loan, is_paid=False))
    loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
    _loan_open(loan)
    overpayment = LoanScheduleService.allocate_payment(loan=loan, amount=amount, payment_date=payment_date)
    LoanScheduleService.credit_overpayment(
        loan=loan, overpayment=overpayment, description=f"Overpayment — loan {loan.application_ref}",
    )
    entry = GeneralLedgerService.record_repayment(
        member=loan.applicant, loan=loan, amount=amount, c2b_transaction=c2b, description=description,
        ledger_origin=ledger_origin, reference=reference, transaction_date=when, notify=False,
    )
    if notify:
        _notify_repayment_after_commit(loan.pk, amount)
    return entry


def _notify_repayment_after_commit(loan_id, amount):
    from django.db import connection

    schema = connection.schema_name

    def send():
        from loans.models.loan_application import LoanApplication
        loan = LoanApplication.objects.get(pk=loan_id)
        if loan.payment_complete:
            from loans.tasks.loan_completion_notification import send_loan_completion_notification_task
            send_loan_completion_notification_task.delay(tenant_schema=schema, loan_id=loan_id)
        else:
            from loans.tasks.repayment_notification import send_repayment_confirmation_task
            send_repayment_confirmation_task.delay(tenant_schema=schema, loan_id=loan_id, amount_paid=str(amount))

    transaction.on_commit(send)


def _close_item(item, status, *, member=None, loan=None, note=""):
    item.status = status
    item.allocated_member = member
    item.allocated_loan = loan
    item.resolved_at = timezone.now()
    item.resolution_note = note
    item.save(update_fields=["status", "allocated_member", "allocated_loan", "resolved_at", "resolution_note"])
    if item.c2b_transaction_id:
        item.c2b_transaction.status = "completed"
        item.c2b_transaction.save(update_fields=["status", "updated_at"])
    if item.bank_transaction_id:
        from banking.models import BankTransaction
        txn = item.bank_transaction
        txn.status = (BankTransaction.Status.REFUNDED if status == SuspenseItem.Status.REFUNDED
                      else BankTransaction.Status.ALLOCATED)
        txn.loan = loan
        txn.save(update_fields=["status", "loan"])


# ─────────────────────────────────────────────────────────────────────────────
# Validation (on request, and again right before the money moves)
# ─────────────────────────────────────────────────────────────────────────────

def _validate(action):
    amount = _q(action.amount)
    if amount <= ZERO:
        raise ReconciliationError("Enter an amount above zero.")
    if not (action.reason or "").strip():
        raise ReconciliationError("Give a reason — it's kept on the audit trail.")

    if action.kind in SUSPENSE_KINDS:
        item = action.suspense_item
        if item is None:
            raise ReconciliationError("Choose the unmatched payment.")
        busy = item.actions.filter(status=ReconciliationAction.Status.PENDING).exclude(pk=action.pk).exists()
        if item.status not in (SuspenseItem.Status.OPEN, SuspenseItem.Status.PENDING) or busy:
            raise ReconciliationError("This payment has already been dealt with or is awaiting approval.")
        if amount != _q(item.amount):
            raise ReconciliationError("The whole payment moves at once.")
        if action.kind == Kind.ALLOCATE_TO_LOAN:
            _loan_open(action.to_loan)
        if action.kind == Kind.ALLOCATE_TO_WALLET and action.to_member is None:
            raise ReconciliationError("Choose the member.")

    if action.kind in WALLET_OUT_KINDS:
        if action.from_member is None:
            raise ReconciliationError("Choose whose balance to use.")
        if amount > wallet_available(action.from_member, exclude_action=action, account_type=action.from_account_type):
            raise ReconciliationError(
                f"That's more than the member's available {_account_label(action.from_account_type)}.")
        if action.kind == Kind.WALLET_TO_LOAN:
            _loan_open(action.to_loan)
            if amount > _loan_due(action.to_loan):
                raise ReconciliationError(
                    f"The loan only has {_cur()} {_loan_due(action.to_loan):,.2f} left to pay — apply no more than that.")
        if action.kind == Kind.WALLET_TO_WALLET:
            if action.to_member is None:
                raise ReconciliationError("Choose who receives the balance.")
            if action.to_member_id == action.from_member_id and \
                    action.to_account_type_id == action.from_account_type_id:
                raise ReconciliationError("Choose a different account or member to receive it.")

    if action.kind in (Kind.REFUND_SUSPENSE, Kind.WALLET_REFUND) and action.refund_method not in REFUND_METHODS:
        raise ReconciliationError("Say how the money was paid back (mobile money, bank or cash).")

    if action.kind in REPAYMENT_KINDS:
        gl = action.ledger_entry
        if gl is None or gl.transaction_type not in REPAYMENT_TYPES or gl.loan_application_id is None:
            raise ReconciliationError("Only a loan repayment can be reversed or moved.")
        if hasattr(gl, "suspense_item"):
            raise ReconciliationError("This repayment has already been reversed.")
        busy = gl.reconciliation_actions.filter(status=ReconciliationAction.Status.PENDING).exclude(pk=action.pk)
        if busy.exists():
            raise ReconciliationError("A change to this repayment is already awaiting approval.")
        if action.kind == Kind.REVERSE_REPAYMENT and amount != _q(gl.amount):
            raise ReconciliationError("The whole repayment is reversed at once.")

    if action.kind == Kind.REPAYMENT_TO_ACCOUNT:
        gl = action.ledger_entry
        if amount > _q(gl.amount):
            raise ReconciliationError(f"The repayment was {_cur()} {_q(gl.amount):,.2f} — move no more than that.")
        if action.to_member is None:
            raise ReconciliationError("Choose whose account receives it.")

    if action.kind == Kind.MOVE_REPAYMENT:
        gl = action.ledger_entry
        if amount > _q(gl.amount):
            raise ReconciliationError(f"The repayment was {_cur()} {_q(gl.amount):,.2f} — move no more than that.")
        _loan_open(action.to_loan)
        if action.to_loan.pk == gl.loan_application_id:
            raise ReconciliationError("Choose a different loan to move it to.")
        if action.to_loan.applicant_id != gl.member_id:
            raise ReconciliationError(
                "Choose one of the same client's loans — to give it to another client, reverse it instead.")


# ─────────────────────────────────────────────────────────────────────────────
# The moves
# ─────────────────────────────────────────────────────────────────────────────

def _locked_item(action):
    item = SuspenseItem.objects.select_for_update().get(pk=action.suspense_item_id)
    action.suspense_item = item
    return item


def _allocate_to_loan(action, by):
    item = _locked_item(action)
    _validate(action)
    _book_suspense_in(item)
    from settings.utils import tenant_localdate
    paid_on = timezone.localtime(item.received_at).date() if item.received_at else tenant_localdate()
    _apply_to_loan(
        action.to_loan, item.amount, payment_date=paid_on, ledger_origin="suspense_allocation",
        description=f"Unmatched payment {item.receipt or '#' + str(item.pk)} assigned — {action.reason}",
        reference=item.receipt or f"SUSP-{item.pk}", c2b=item.c2b_transaction, when=item.received_at,
    )
    _close_item(item, SuspenseItem.Status.ALLOCATED, member=action.to_loan.applicant, loan=action.to_loan,
                note=action.reason)
    return f"{_cur()} {item.amount:,.2f} applied to loan {action.to_loan.application_ref}."


def _allocate_to_wallet(action, by):
    from finance.services import accounting_service as acct
    from finance.services.wallet_service import WalletService
    item = _locked_item(action)
    _validate(action)
    _book_suspense_in(item)
    to = action.to_account_type
    WalletService.credit_wallet(
        account=wallet_for(action.to_member, to), amount=item.amount, c2b_transaction=item.c2b_transaction,
        description=f"Unmatched payment {item.receipt or '#' + str(item.pk)} assigned to "
                    f"{_account_label(to)} — {action.reason}",
    )
    _post("suspense_to_wallet", action.pk, f"Unmatched payment to member {_account_label(to)}",
          [{"account": acct.SUSPENSE, "debit": item.amount, "member": action.to_member},
           {"account": _ledger_code(to), "credit": item.amount, "member": action.to_member}],
          reference=item.receipt, created_by=by)
    _close_item(item, SuspenseItem.Status.ALLOCATED, member=action.to_member, note=action.reason)
    return f"{_cur()} {item.amount:,.2f} added to {action.to_member.full_name}'s {_account_label(to)}."


def _refund_suspense(action, by):
    from finance.services import accounting_service as acct
    item = _locked_item(action)
    _validate(action)
    _book_suspense_in(item)
    _post("suspense_refund", action.pk, "Unmatched payment refunded",
          [{"account": acct.SUSPENSE, "debit": item.amount},
           {"account": _refund_account(action.refund_method), "credit": item.amount}],
          reference=item.receipt, created_by=by)
    _close_item(item, SuspenseItem.Status.REFUNDED, note=action.reason)
    return f"{_cur()} {item.amount:,.2f} marked as refunded by {action.refund_method.title()}."


def _suspense_to_capital(action, by):
    """The owner topped up the paybill with their own money: equity, not a client payment or income."""
    from finance.services import accounting_service as acct
    item = _locked_item(action)
    _validate(action)
    _book_suspense_in(item)
    _post("suspense_capital", action.pk, "Owner's money paid in (from unmatched payments)",
          [{"account": acct.SUSPENSE, "debit": item.amount},
           {"account": acct.CAPITAL, "credit": item.amount}],
          reference=item.receipt, created_by=by)
    _close_item(item, SuspenseItem.Status.CAPITAL, note=action.reason)
    return f"{_cur()} {item.amount:,.2f} recorded as owner's capital."


def _wallet_debit(action, description):
    from finance.services.wallet_service import WalletService
    wallet = MemberWalletAccount.objects.select_for_update().get(
        pk=wallet_for(action.from_member, action.from_account_type).pk)
    _validate(action)
    WalletService.debit_wallet(account=wallet, amount=action.amount, description=description,
                               reference=f"RECON-{action.pk}")


def _wallet_to_loan(action, by):
    loan, src = action.to_loan, action.from_account_type
    what = _account_label(src)
    _wallet_debit(action, f"Applied to loan {loan.application_ref} — {action.reason}")
    whose = "" if loan.applicant_id == action.from_member_id else f" (from {action.from_member.full_name}'s {what})"
    # The books take the cash from this account type's liability (accounting_service.cash_account_for).
    origin = "wallet_apply" if src is None else f"wallet_apply:{src.pk}"
    _apply_to_loan(
        loan, action.amount, payment_date=None, ledger_origin=origin,
        description=f"Paid from {what}{whose} — {action.reason}", reference=f"RECON-{action.pk}",
    )
    return f"{_cur()} {action.amount:,.2f} from {action.from_member.full_name}'s {what} applied to loan {loan.application_ref}."


def _wallet_to_wallet(action, by):
    from finance.services import accounting_service as acct
    from finance.services.wallet_service import WalletService
    src, dst = action.from_account_type, action.to_account_type
    same = action.to_member_id == action.from_member_id
    to_text = _account_label(dst) if same else f"{action.to_member.full_name} ({_account_label(dst)})"
    from_text = _account_label(src) if same else f"{action.from_member.full_name} ({_account_label(src)})"
    _wallet_debit(action, f"Transferred to {to_text} — {action.reason}")
    WalletService.credit_wallet(account=wallet_for(action.to_member, dst), amount=action.amount,
                                description=f"Transferred from {from_text} — {action.reason}")
    _post("wallet_transfer", action.pk, "Member account transfer",
          [{"account": _ledger_code(src), "debit": action.amount, "member": action.from_member},
           {"account": _ledger_code(dst), "credit": action.amount, "member": action.to_member}],
          reference=f"RECON-{action.pk}", created_by=by)
    if same:
        return (f"{_cur()} {action.amount:,.2f} moved from {action.from_member.full_name}'s {_account_label(src)} "
                f"to their {_account_label(dst)}.")
    return f"{_cur()} {action.amount:,.2f} moved from {from_text} to {to_text}."


def _wallet_refund(action, by):
    from finance.services import accounting_service as acct
    _wallet_debit(action, f"Refunded by {action.refund_method.title()} — {action.reason}")
    _post("wallet_refund", action.pk, f"Member {_account_label(action.from_account_type)} refunded",
          [{"account": _ledger_code(action.from_account_type), "debit": action.amount, "member": action.from_member},
           {"account": _refund_account(action.refund_method), "credit": action.amount, "member": action.from_member}],
          reference=f"RECON-{action.pk}", created_by=by)
    return (f"{_cur()} {action.amount:,.2f} of {action.from_member.full_name}'s {_account_label(action.from_account_type)} "
            f"refunded by {action.refund_method.title()}.")


def _reverse_repayment(action, by):
    """
    Take a repayment off a loan and park the money in Suspense to be assigned
    again. Money comes off the top of the stack — any overpayment it left in
    the member's balance first, then the newest installments — which lands
    the schedule exactly where it would be had the payment never come in.
    """
    gl = GeneralLedger.objects.select_for_update().get(pk=action.ledger_entry_id)
    action.ledger_entry = gl
    _validate(action)
    loan, item = _unwind_repayment(gl, action, by)
    return (f"{_cur()} {item.amount:,.2f} taken off loan {loan.application_ref} and moved to unmatched payments "
            "— assign it to the right loan from there.")


def _unwind_repayment(gl, action, by):
    """Take repayment `gl` off its loan into a new Suspense item. Returns (loan, item)."""
    from finance.services import accounting_service as acct
    from finance.services.general_ledger_service import GeneralLedgerService
    from finance.services.wallet_service import WalletService
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    rows = list(LoanRepaymentSchedule.objects.select_for_update().filter(loan_id=gl.loan_application_id)
                .order_by("-due_date", "-installment_number"))
    loan = LoanApplication.objects.select_for_update().get(pk=gl.loan_application_id)
    member = gl.member
    amount = _q(gl.amount)

    on_schedule = sum((_q(r.amount_paid) for r in rows), ZERO)
    overpaid = max(_net_repaid(loan) - on_schedule, ZERO)
    from_wallet = min(amount, overpaid)
    from_schedule = amount - from_wallet
    if from_schedule > on_schedule:
        raise ReconciliationError("The loan's schedule doesn't hold this much — it may have been adjusted since.")
    if from_wallet > 0:
        wallet = wallet_for(member)
        if _q(wallet.balance) < from_wallet:
            raise ReconciliationError(
                f"{_cur()} {from_wallet:,.2f} of this payment went to {member.full_name}'s balance and has since been "
                "used — reverse that first.")
        WalletService.debit_wallet(account=wallet, amount=from_wallet, reference=f"RECON-{action.pk}",
                                   description=f"Overpayment taken back — repayment reversed ({action.reason})")

    left = from_schedule
    for row in rows:
        if left <= 0:
            break
        take = min(_q(row.amount_paid), left)
        if take <= 0:
            continue
        row.amount_paid = _q(row.amount_paid) - take
        if row.amount_paid < row.total_due:
            row.is_paid, row.paid_on = False, None
        row.save(update_fields=["amount_paid", "is_paid", "paid_on"])
        left -= take

    GeneralLedgerService.record_reversal(
        gl, amount, user=getattr(by, "user", None),
        description=f"Repayment {gl.mpesa_receipt or gl.reference or '#' + str(gl.pk)} reversed — {action.reason}",
    )
    from commissions.services.commission_service import CommissionService
    CommissionService.on_repayment_reversed(gl)
    was_closed = loan.loan_status == LoanApplication.LoanStatus.CLOSED
    loan.recalculate_outstanding_balance()
    if loan.repayment_schedule.filter(is_paid=False).exists():
        loan.payment_complete = False
        if was_closed:
            loan.loan_status = LoanApplication.LoanStatus.ACTIVE
        loan.save(update_fields=["payment_complete", "loan_status"])
        if was_closed and _books_on():
            acct._guarded("loan_close", loan.pk, acct.reverse_source, "loan_close", loan.pk, "Loan reopened")

    c2b = gl.c2b_transaction
    item = SuspenseItem.objects.create(
        source=SuspenseItem.Source.REVERSAL, amount=amount, received_at=gl.transaction_date,
        receipt=(gl.mpesa_receipt or gl.reference or "")[:64], payer_phone=(c2b.msisdn if c2b else "") or "",
        payer_name=member.full_name[:150], account_reference=(member.id_number or "")[:64],
        reversed_entry=gl, original_member=member,
    )
    _book_suspense_in(item)
    action.suspense_item = item
    action.save(update_fields=["suspense_item"])
    return loan, item


def _move_repayment(action, by):
    """
    Move all or part of a repayment to another of the same client's loans.

    Built from moves the books already handle: the repayment is reversed into
    Suspense, then the amount being moved is assigned to the other loan and
    the rest re-applied to the original loan — both as of the original payment
    date. One action, one approval; the ledger shows the reversal and the two
    re-applications.
    """
    from loans.models.loan_application import LoanApplication

    gl = GeneralLedger.objects.select_for_update().get(pk=action.ledger_entry_id)
    action.ledger_entry = gl
    _validate(action)
    from_loan, item = _unwind_repayment(gl, action, by)
    to_loan = action.to_loan
    moved, kept = _q(action.amount), _q(item.amount) - _q(action.amount)
    receipt = item.receipt or f"SUSP-{item.pk}"
    paid_on = timezone.localtime(item.received_at).date() if item.received_at else None

    if kept > 0:
        from_loan = LoanApplication.objects.get(pk=from_loan.pk)
        _apply_to_loan(
            from_loan, kept, payment_date=paid_on, ledger_origin="suspense_allocation",
            description=f"Repayment {receipt} re-applied — {_cur()} {moved:,.2f} moved to {to_loan.application_ref}",
            reference=receipt, when=item.received_at,
        )
    _apply_to_loan(
        to_loan, moved, payment_date=paid_on, ledger_origin="suspense_allocation",
        description=f"Repayment {receipt} moved from {from_loan.application_ref} — {action.reason}",
        reference=receipt, when=item.received_at,
    )
    _close_item(item, SuspenseItem.Status.ALLOCATED, member=to_loan.applicant, loan=to_loan, note=action.reason)
    return (f"{_cur()} {moved:,.2f} moved from loan {from_loan.application_ref} to {to_loan.application_ref}"
            + (f"; {_cur()} {kept:,.2f} stays on {from_loan.application_ref}." if kept > 0 else "."))


def _repayment_to_account(action, by):
    """
    Move all or part of a repayment off its loan into a member account — e.g.
    the client meant to pay their Repossession account. Same shape as
    _move_repayment: the repayment is reversed into Suspense, the amount moved
    is credited to the account (Dr Suspense / Cr the account's liability) and
    the rest re-applied to the original loan.
    """
    from finance.services.wallet_service import WalletService
    from finance.services import accounting_service as acct
    from loans.models.loan_application import LoanApplication

    gl = GeneralLedger.objects.select_for_update().get(pk=action.ledger_entry_id)
    action.ledger_entry = gl
    _validate(action)
    from_loan, item = _unwind_repayment(gl, action, by)
    moved, kept = _q(action.amount), _q(item.amount) - _q(action.amount)
    receipt = item.receipt or f"SUSP-{item.pk}"
    paid_on = timezone.localtime(item.received_at).date() if item.received_at else None
    dst, member = action.to_account_type, action.to_member
    what = _account_label(dst)

    if kept > 0:
        from_loan = LoanApplication.objects.get(pk=from_loan.pk)
        _apply_to_loan(
            from_loan, kept, payment_date=paid_on, ledger_origin="suspense_allocation",
            description=f"Repayment {receipt} re-applied — {_cur()} {moved:,.2f} moved to {what}",
            reference=receipt, when=item.received_at,
        )
    WalletService.credit_wallet(
        account=wallet_for(member, dst), amount=moved,
        description=f"Repayment {receipt} moved from loan {from_loan.application_ref} — {action.reason}",
    )
    _post("suspense_to_wallet", action.pk, f"Repayment moved to member {what}",
          [{"account": acct.SUSPENSE, "debit": moved, "member": member},
           {"account": _ledger_code(dst), "credit": moved, "member": member}],
          reference=receipt, created_by=by)
    _close_item(item, SuspenseItem.Status.ALLOCATED, member=member,
                loan=from_loan if kept > 0 else None, note=action.reason)
    whose = "" if member.pk == gl.member_id else f"{member.full_name}'s "
    return (f"{_cur()} {moved:,.2f} moved from loan {from_loan.application_ref} to {whose}{what}"
            + (f"; {_cur()} {kept:,.2f} stays on {from_loan.application_ref}." if kept > 0 else "."))


EXECUTORS = {
    Kind.ALLOCATE_TO_LOAN: _allocate_to_loan,
    Kind.ALLOCATE_TO_WALLET: _allocate_to_wallet,
    Kind.REFUND_SUSPENSE: _refund_suspense,
    Kind.SUSPENSE_TO_CAPITAL: _suspense_to_capital,
    Kind.WALLET_TO_LOAN: _wallet_to_loan,
    Kind.WALLET_TO_WALLET: _wallet_to_wallet,
    Kind.WALLET_REFUND: _wallet_refund,
    Kind.REVERSE_REPAYMENT: _reverse_repayment,
    Kind.MOVE_REPAYMENT: _move_repayment,
    Kind.REPAYMENT_TO_ACCOUNT: _repayment_to_account,
}


# ─────────────────────────────────────────────────────────────────────────────
# Request / approve / reject
# ─────────────────────────────────────────────────────────────────────────────

def _execute(action, by):
    try:
        with transaction.atomic():
            result = EXECUTORS[action.kind](action, by)
    except (ReconciliationError, ValueError) as exc:
        raise ReconciliationError(str(exc)) from exc
    action.status = ReconciliationAction.Status.DONE
    action.decided_by = action.decided_by or by
    action.decided_at = action.decided_at or timezone.now()
    action.result = result
    action.save(update_fields=["status", "decided_by", "decided_at", "result"])
    logger.info("[Reconciliation] #%s %s done by %s: %s", action.pk, action.kind, by, result)
    return action


def request_action(*, kind, amount, reason, requested_by, **fields):
    """
    Record a move and carry it out — or, when approval applies, leave it
    pending for another business admin. Raises ReconciliationError.
    """
    if kind not in EXECUTORS:
        raise ReconciliationError("Unknown action.")
    if kind == Kind.SUSPENSE_TO_CAPITAL and getattr(requested_by, "role", None) != "business_admin":
        raise ReconciliationError("Only a business admin can record money as owner's capital.")
    action = ReconciliationAction(kind=kind, amount=_q(amount), reason=(reason or "").strip(),
                                  requested_by=requested_by, **fields)
    if kind in SUSPENSE_KINDS and action.suspense_item is not None and not amount:
        action.amount = _q(action.suspense_item.amount)
    if kind in REPAYMENT_KINDS and action.ledger_entry is not None and not amount:
        action.amount = _q(action.ledger_entry.amount)
    if kind == Kind.REPAYMENT_TO_ACCOUNT and action.to_member is None and action.ledger_entry is not None:
        action.to_member = action.ledger_entry.member
    _validate(action)

    with transaction.atomic():
        action.save()
        if ReconciliationSettings.get().needs_approval(action.amount):
            if action.suspense_item is not None:
                action.suspense_item.status = SuspenseItem.Status.PENDING
                action.suspense_item.save(update_fields=["status"])
            _log("request", action, f"Requested approval: {action.get_kind_display().lower()} — "
                                    f"{_cur()} {action.amount:,.2f}. Reason: {action.reason}")
            return action
        return _execute(action, requested_by)


def approve(action, user, note=""):
    if action.status != ReconciliationAction.Status.PENDING:
        raise ReconciliationError("This request has already been decided.")
    if user.role != "business_admin":
        raise ReconciliationError("Only a business admin can approve.")
    if action.requested_by_id == user.pk:
        raise ReconciliationError("Someone else has to approve your own request.")
    action.decided_by, action.decided_at, action.decision_note = user, timezone.now(), note
    try:
        return _execute(action, user)
    except ReconciliationError as exc:
        ReconciliationAction.objects.filter(pk=action.pk).update(
            status=ReconciliationAction.Status.FAILED, result=str(exc),
            decided_by=user, decided_at=timezone.now(), decision_note=note,
        )
        _reopen_item(action)
        _log("failed", action, f"Approval failed: {action.get_kind_display().lower()} — "
                               f"{_cur()} {action.amount:,.2f}. {exc}")
        raise


def reject(action, user, note=""):
    if action.status != ReconciliationAction.Status.PENDING:
        raise ReconciliationError("This request has already been decided.")
    if user.role != "business_admin" and action.requested_by_id != user.pk:
        raise ReconciliationError("Only a business admin, or whoever asked, can turn this down.")
    with transaction.atomic():
        action.status = ReconciliationAction.Status.REJECTED
        action.decided_by, action.decided_at, action.decision_note = user, timezone.now(), note
        action.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
        _reopen_item(action)
    return action


def _log(kind, action, summary):
    from tenantaudit.activity import log_event
    log_event("reconciliation", kind, summary, object_type="ReconciliationAction", object_id=action.pk,
              object_label=f"#{action.pk}", member_id=action.to_member_id or action.from_member_id,
              loan_id=action.to_loan_id)


def _reopen_item(action):
    if action.suspense_item_id and action.kind in SUSPENSE_KINDS:
        SuspenseItem.objects.filter(pk=action.suspense_item_id, status=SuspenseItem.Status.PENDING).update(
            status=SuspenseItem.Status.OPEN)
