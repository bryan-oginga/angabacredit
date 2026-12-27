"""
Double-entry posting — the single place journal entries are written.

Every money path already funnels through GeneralLedgerService (M-Pesa B2C/C2B,
STK/USSD, manual, bulk import), the rollover service or the expense views;
those call the `hook_*` functions here, which:

  - do nothing at all unless this tenant's LedgerSettings.enabled is on —
    existing tenants keep their exact current behaviour until they're opted
    in with `manage.py enable_accounting`;
  - run the posting in a savepoint and never raise: if a posting fails, the
    repayment/disbursement still goes through and a PostingFailure row is
    left for `manage.py accounting_retry`.

Basis: cash. Interest, fees and penalties become income when collected
(withheld fees at disbursement count as collected). The only receivable
carried is loan principal (1210).

Posting rules
  disbursement   Dr 1210 principal       Cr cash (amount paid out), Cr 4020 (fees withheld),
                                         Cr 4010 (interest withheld — deduct-interest products)
  repayment      Dr cash                 Cr 4040 penalty / 4020 fees / 4010 interest / 1210 principal
                                         (split = target − already posted, see accounting_math),
                                         Cr 2010 any overpayment
  loan closed    any principal left on 1210 (discounts, rounding) → Dr 5910
  rollover       Dr 1210 new loan        Cr 1210 old loan, Cr income for the unpaid interest/fees/
                                         penalty capitalised into the new principal
  top-up         as disbursement, with the old loan's balance cleared out of the principal the
                 same way as a rollover (the rest goes out as cash)
  expense        Dr expense account      Cr 1010 cash
"""
import logging
import re
import uuid
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from finance.models.accounting import Account, JournalEntry, JournalLine, LedgerSettings, PostingFailure
from finance.services import accounting_math as am

logger = logging.getLogger("finance.accounting")

ZERO = am.ZERO

# code, name, type, is_cash, description
DEFAULT_ACCOUNTS = [
    ("1010", "Cash on Hand", "asset", True, "Cash received and paid out by hand"),
    ("1020", "MTN Mobile Money", "asset", True, "MTN MoMo collections / payout float"),
    ("1022", "Airtel Money", "asset", True, "Airtel Money collections / payout float"),
    ("1030", "Bank", "asset", True, "Main bank account"),
    # Angaba's banks (Uganda), each its own cash account so it reconciles against its own statement.
    # 1031–1039 stay free for bank integrations (bank_account_code).
    ("1040", "Equity Bank", "asset", True, "Equity Bank Uganda account"),
    ("1041", "KCB Bank", "asset", True, "KCB Bank Uganda account"),
    ("1042", "Centenary Bank", "asset", True, "Centenary Bank account"),
    ("1043", "Stanbic Bank", "asset", True, "Stanbic Bank Uganda account"),
    ("1210", "Loans Receivable - Principal", "asset", False, "Principal owed by borrowers"),
    ("1290", "Loan Loss Allowance", "asset", False, "Contra-asset: provision against bad loans"),
    ("2010", "Member Wallets & Overpayments", "liability", False, "Money held for members"),
    ("2020", "Suspense", "liability", False, "Unidentified receipts / amounts to investigate"),
    ("2030", "Group Savings (security)", "liability", False, "Group lending members' security savings"),
    ("2040", "Charges Collected for Others", "liability", False,
     "Loan charges passed on to someone else (insurance, tracking, NTSA…) — owed, not income"),
    ("3010", "Owner's Capital", "equity", False, ""),
    ("3020", "Retained Earnings", "equity", False, ""),
    ("3090", "Opening Balances", "equity", False, "Balances brought in from a previous system"),
    ("4010", "Interest Income", "income", False, ""),
    ("4020", "Fee Income", "income", False, "Processing and legal fees"),
    ("4040", "Penalty Income", "income", False, ""),
    ("4090", "Other Income", "income", False, ""),
    ("5900", "Bad Debts Written Off", "expense", False, ""),
    ("5910", "Discounts & Adjustments", "expense", False, "Early-repayment discounts, rounding"),
]

PRINCIPAL, INTEREST, FEE, PENALTY = "1210", "4010", "4020", "4040"
CASH, MPESA, BANK, WALLET, SUSPENSE, OPENING, DISCOUNTS = "1010", "1020", "1030", "2010", "2020", "3090", "5910"
CAPITAL = "3010"
AIRTEL = "1022"
# A staff-entered payment method ("via MPESA" in the description) → the money account it moved through.
# MPESA is the engine's name for the main mobile-money account, MTN Mobile Money here.
METHOD_ACCOUNTS = {"MPESA": MPESA, "AIRTEL": AIRTEL, "BANK": BANK, "CASH": CASH}
BAD_DEBTS = "5900"
GROUP_SAVINGS = "2030"
FOR_OTHERS = "2040"
COMPONENT_ACCOUNTS = {"principal": PRINCIPAL, "interest": INTEREST, "fee": FEE, "penalty": PENALTY}
EXPENSE_CODE_RANGE = (5100, 5899)


# ─────────────────────────────────────────────────────────────────────────────
# Switch
# ─────────────────────────────────────────────────────────────────────────────

def is_enabled() -> bool:
    """
    Off unless this tenant's LedgerSettings says on. filter().first(), never
    get_or_create: a disabled tenant must not even gain a settings row.

    Savepoint + catch-all: hooks run inside live repayment transactions, and
    if this code is deployed before the accounting migration has reached a
    tenant, a failed query would otherwise abort that whole transaction.
    """
    try:
        with transaction.atomic():
            settings = LedgerSettings.objects.filter(pk=1).first()
    except Exception:
        logger.warning("[Accounting] could not read LedgerSettings — treating accounting as off", exc_info=True)
        return False
    return bool(settings and settings.enabled)


def seed_chart_of_accounts():
    for code, name, type_, is_cash, description in DEFAULT_ACCOUNTS:
        Account.objects.get_or_create(
            code=code,
            defaults={"name": name, "type": type_, "is_cash": is_cash, "is_system": True, "description": description},
        )


def enable_for_new_tenant():
    """Provisioning: a brand-new tenant starts with accounting on. Never touches a tenant with history."""
    from finance.models.general_ledger import GeneralLedger
    if LedgerSettings.objects.filter(pk=1).exists():
        return False
    if GeneralLedger.objects.exists():
        logger.warning("[Accounting] tenant already has ledger history — not auto-enabling; use enable_accounting")
        return False
    seed_chart_of_accounts()
    LedgerSettings.objects.create(pk=1, enabled=True, enabled_on=_today())
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Core posting
# ─────────────────────────────────────────────────────────────────────────────

def _today():
    from settings.utils import tenant_localdate
    return tenant_localdate()


def _local_date(dt):
    from settings.utils import tenant_localdate
    return tenant_localdate(dt) if dt else _today()



def ensure_account(code) -> Account:
    """An account from DEFAULT_ACCOUNTS, created if the tenant's chart predates it."""
    for c, name, type_, is_cash, description in DEFAULT_ACCOUNTS:
        if c == code:
            return Account.objects.get_or_create(code=c, defaults={
                "name": name, "type": type_, "is_cash": is_cash, "is_system": True, "description": description,
            })[0]
    return account(code)


def account(code) -> Account:
    if isinstance(code, Account):
        return code
    try:
        return Account.objects.get(code=code)
    except Account.DoesNotExist:
        # A default account the tenant's chart predates (e.g. 1022 Airtel Money): add it.
        if any(c == code for c, *_ in DEFAULT_ACCOUNTS):
            return ensure_account(code)
        raise


def post(*, date, memo, lines, source_type, source_id, reference="", branch_id=None, created_by=None):
    """
    Write one balanced journal entry. lines: dicts with account (code or
    Account), debit or credit (positive Decimal; a negative amount flips
    side), optional loan, member, memo.

    Idempotent per (source_type, source_id): an active entry for the source
    is returned unchanged. Zero lines are dropped; an all-zero entry is not
    written (returns None).
    """
    existing = JournalEntry.objects.filter(
        source_type=source_type, source_id=str(source_id), is_reversed=False, reversal_of__isnull=True,
    ).first()
    if existing:
        return existing

    clean = []
    for line in lines:
        debit, credit = am.q(line.get("debit")), am.q(line.get("credit"))
        if debit < 0:
            debit, credit = ZERO, credit - debit
        if credit < 0:
            debit, credit = debit - credit, ZERO
        net = debit - credit
        if net == 0:
            continue
        clean.append({**line, "debit": net if net > 0 else ZERO, "credit": -net if net < 0 else ZERO})
    if not clean:
        return None
    total_dr = sum((l["debit"] for l in clean), ZERO)
    total_cr = sum((l["credit"] for l in clean), ZERO)
    if total_dr != total_cr:
        raise ValueError(f"Unbalanced journal for {source_type}:{source_id} — Dr {total_dr} ≠ Cr {total_cr}")

    with transaction.atomic():
        entry = JournalEntry.objects.create(
            date=date, memo=memo[:255], reference=(reference or "")[:100], source_type=source_type,
            source_id=str(source_id), branch_id=branch_id, created_by=created_by,
        )
        JournalLine.objects.bulk_create([
            JournalLine(
                entry=entry, account=account(l["account"]), debit=l["debit"], credit=l["credit"],
                memo=(l.get("memo") or "")[:255], branch_id=l.get("branch_id", branch_id),
                loan=l.get("loan"), member=l.get("member"),
            )
            for l in clean
        ])
    return entry


def reverse(entry, *, date=None, memo=None, created_by=None):
    """Post the mirror image of `entry` and flag it reversed, freeing its source to be posted again."""
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.is_reversed:
            return None
        rev = JournalEntry.objects.create(
            date=date or _today(), memo=(memo or f"Reversal of: {entry.memo}")[:255], reference=entry.reference,
            source_type=entry.source_type, source_id=entry.source_id, branch_id=entry.branch_id,
            created_by=created_by, reversal_of=entry,
        )
        JournalLine.objects.bulk_create([
            JournalLine(entry=rev, account_id=l.account_id, debit=l.credit, credit=l.debit, memo=l.memo,
                        branch_id=l.branch_id, loan_id=l.loan_id, member_id=l.member_id)
            for l in entry.lines.all()
        ])
        entry.is_reversed = True
        entry.save(update_fields=["is_reversed"])
    return rev


def _guarded(source_type, source_id, fn, *args):
    """Run a posting in a savepoint; on any error log it, record a PostingFailure, and carry on."""
    try:
        with transaction.atomic():
            return fn(*args)
    except Exception as exc:
        logger.exception("[Accounting] posting failed for %s:%s", source_type, source_id)
        try:
            PostingFailure.objects.create(source_type=source_type, source_id=str(source_id), error=str(exc)[:4000])
        except Exception:
            logger.exception("[Accounting] could not record PostingFailure")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Loan helpers
# ─────────────────────────────────────────────────────────────────────────────

def ensure_components(loan):
    """Store each installment's principal/interest/fee split (once — later postings rely on it staying put)."""
    rows = list(loan.repayment_schedule.order_by("due_date", "installment_number"))
    if not rows or all(r.principal_due is not None for r in rows):
        return rows

    # Best: the terms engine's own split, if it reproduces these installments
    # exactly (it does for every schedule the system generated itself).
    if not loan.imported_from and loan.disbursement_date:
        try:
            from loans.services.loan_terms import loan_schedule
            engine_rows = loan_schedule(loan, _local_date(loan.disbursement_date), total=loan.total_repayment)
        except Exception:
            engine_rows = None
        if (engine_rows and len(engine_rows) == len(rows)
                and all(e.amount == r.amount_due and e.principal >= 0 and e.interest >= 0 and e.fee >= 0
                        for e, r in zip(engine_rows, rows))):
            for row, e in zip(rows, engine_rows):
                row.principal_due, row.interest_due, row.fee_due = e.principal, e.interest, e.fee
            type(rows[0]).objects.bulk_update(rows, ["principal_due", "interest_due", "fee_due"])
            return rows

    weights = None
    if not loan.imported_from and loan.interest_rate:
        from settings.models.financial_settings import FinancialSettings
        fs = FinancialSettings.objects.first()
        if fs and fs.interest_calculation_method == FinancialSettings.InterestCalculationMethod.REDUCING_BALANCE:
            from loans.services.interest_calculator import reducing_balance_installments
            weights = [i for _, i in reducing_balance_installments(loan.principal_amount, loan.interest_rate, len(rows))]

    # Interest withheld at disbursement was collected there, not by the installments.
    scheduled_interest = am.q(loan.loan_yield or 0) - am.q(getattr(loan, "interest_withheld", 0) or 0)
    split = am.split_installments(loan.principal_amount, scheduled_interest, [r.amount_due for r in rows], weights)
    for row, comp in zip(rows, split):
        row.principal_due, row.interest_due, row.fee_due = comp["principal"], comp["interest"], comp["fee"]
    type(rows[0]).objects.bulk_update(rows, ["principal_due", "interest_due", "fee_due"])
    return rows


def _row_state(rows, paid_override=None):
    return [
        {
            "amount_due": r.amount_due, "penalty": r.penalty_amount,
            "components": {"principal": r.principal_due, "interest": r.interest_due, "fee": r.fee_due},
            "paid": paid_override[i] if paid_override is not None else r.amount_paid,
        }
        for i, r in enumerate(rows)
    ]


def _account_balance(code, **filters):
    """Debit-minus-credit total on an account, filtered (e.g. loan=...)."""
    agg = JournalLine.objects.filter(account__code=code, **filters).aggregate(d=Sum("debit"), c=Sum("credit"))
    return am.q(agg["d"]) - am.q(agg["c"])


def _posted_repayment_components(loan):
    """What earlier repayment postings already credited, per component (reversals net out)."""
    out = {}
    for comp, code in COMPONENT_ACCOUNTS.items():
        out[comp] = -_account_balance(code, loan=loan, entry__source_type="repayment")
    # Part of the fee portion may have gone to Charges Collected for Others.
    out["fee"] += -_account_balance(FOR_OTHERS, loan=loan, entry__source_type="repayment")
    # Recovered principal (see post_repayment) was credited to bad debts, not receivable.
    out["principal"] += -_account_balance(BAD_DEBTS, loan=loan, entry__source_type="repayment")
    return out


def charges_for_others(loan):
    """
    (withheld, repaid): the loan's charges marked "collected for someone else"
    (insurance, tracking, NTSA… passed on, not income), split by how they're
    collected. A product charge counts when it's ticked on the loan's entry or,
    for loans priced before it was ticked, on the product today.
    """
    product = getattr(loan, "loan_product", None)
    ticked = {c.get("name") for c in (getattr(product, "charges", None) or []) if c.get("for_others")}
    withheld = repaid = ZERO
    for f in getattr(loan, "extra_fees", None) or []:
        if f.get("skip") or f.get("amount") in (None, ""):
            continue
        if not (f.get("for_others") or (f.get("source") == "product" and f.get("name") in ticked)):
            continue
        amount = am.q(f.get("amount"))
        if f.get("deduct"):
            withheld += amount
        else:
            repaid += amount
    return withheld, repaid


def _split_fee(loan, fee, rows=None):
    """A repayment's fee portion → (fee income, collected for others), in proportion to the loan's fees."""
    _, repaid = charges_for_others(loan)
    if fee <= 0 or repaid <= 0:
        return fee, ZERO
    rows = rows if rows is not None else list(loan.repayment_schedule.all())
    total_fee = sum((am.q(r.fee_due) for r in rows if r.fee_due), ZERO)
    if total_fee <= 0:
        return fee, ZERO
    others = am.q(fee * min(repaid / total_fee, Decimal("1")))
    return fee - others, others


def _branch_id(loan=None, member=None):
    if loan is not None and loan.branch_id:
        return loan.branch_id
    if member is not None:
        return member.branch_id
    return None


_MANUAL_METHOD = re.compile(r"via (MPESA|AIRTEL|BANK|CASH|SAVINGS|PAYROLL)\b", re.IGNORECASE)
PAYROLL_CLEARING = "2300"  # payroll.services.payroll_service: staff loan repayments deducted from salary


def bank_account_code(connection) -> str:
    """
    The cash account for one bank integration (banking.BankConnection) — its
    own account (1031, 1032…) so each bank account reconciles against its own
    statement. Created the first time the books need it.
    """
    from django.db import IntegrityError
    # Mobile money APIs post to their wallet's account (MTN MoMo → 1020 MTN Mobile Money).
    fixed = getattr(connection.provider_class, "ledger_account", "") if connection.provider_class else ""
    if fixed and Account.objects.filter(code=fixed).exists():
        return fixed
    if connection.ledger_account_code and Account.objects.filter(code=connection.ledger_account_code).exists():
        return connection.ledger_account_code
    code = connection.ledger_account_code or next_code(1031, 1100)
    if code is None:
        logger.warning("[Accounting] no free 1031–1099 code for bank connection %s — using %s", connection.pk, BANK)
        return BANK
    try:
        with transaction.atomic():
            Account.objects.get_or_create(code=code, defaults={
                "name": f"{connection.display_name} {connection.account_number}"[:120], "type": Account.Type.ASSET,
                "is_cash": True, "description": "Bank integration account",
            })
    except IntegrityError:
        pass
    if connection.ledger_account_code != code:
        connection.ledger_account_code = code
        connection.save(update_fields=["ledger_account_code"])
    return code


def _bank_connection_for(origin):
    from banking.models import BankConnection
    try:
        return BankConnection.objects.filter(pk=int(origin.split(":", 1)[1])).first()
    except (ValueError, IndexError):
        return None


def member_account_code(account_type) -> str:
    """
    The liability account for one member account type (finance.MemberAccountType)
    — its own account (2101, 2102…) so e.g. money held for repossessions shows
    separately from overpayments. None → 2010 Member Wallets (Client balance).
    Created the first time the books need it.
    """
    from django.db import IntegrityError
    if account_type is None:
        return WALLET
    if account_type.ledger_account_code and Account.objects.filter(code=account_type.ledger_account_code).exists():
        return account_type.ledger_account_code
    code = account_type.ledger_account_code or next_code(2101, 2200)
    if code is None:
        logger.warning("[Accounting] no free 2101–2199 code for account type %s — using %s", account_type.pk, WALLET)
        return WALLET
    try:
        with transaction.atomic():
            Account.objects.get_or_create(code=code, defaults={
                "name": f"Member {account_type.name} Accounts"[:120], "type": Account.Type.LIABILITY,
                "description": f"Money held for members — {account_type.name} ({account_type.code})",
            })
    except IntegrityError:
        pass
    if account_type.ledger_account_code != code:
        account_type.ledger_account_code = code
        account_type.save(update_fields=["ledger_account_code"])
    return code


def _member_account_type_for(origin):
    from finance.models.member_wallet import MemberAccountType
    try:
        return MemberAccountType.objects.filter(pk=int(origin.split(":", 1)[1])).first()
    except (ValueError, IndexError):
        return None


KOPOKOPO = "1025"


def kopokopo_account_code() -> str:
    """
    Cash account for money held in the lender's Kopo Kopo wallet — its own
    account, so it reconciles against the Kopo Kopo statement rather than the
    M-Pesa float. Created the first time the books need it.
    """
    from django.db import IntegrityError
    try:
        with transaction.atomic():
            Account.objects.get_or_create(code=KOPOKOPO, defaults={
                "name": "Kopo Kopo", "type": Account.Type.ASSET, "is_cash": True,
                "description": "Kopo Kopo till / wallet (repayments in, disbursements out)",
            })
    except IntegrityError:
        pass
    return KOPOKOPO


def manual_method(gl_entry) -> str:
    """"MPESA" / "AIRTEL" / "BANK" / "CASH"… from a staff-entered payment's description ("" if unnamed)."""
    found = _MANUAL_METHOD.search(gl_entry.description or "")
    return found.group(1).upper() if found else ""


def cash_account_for(gl_entry) -> str:
    origin = gl_entry.ledger_origin or ""
    if origin.startswith("kopokopo"):
        # kopokopo_c2b / kopokopo_stk / kopokopo_b2c — before the "mpesa"/"stk" test below.
        return kopokopo_account_code()
    if origin.startswith("bank:"):
        connection = _bank_connection_for(origin)  # banking.BankConnection.ledger_origin
        return bank_account_code(connection) if connection else BANK
    if origin == "bulk_import":
        return OPENING  # historic money that moved in the previous system
    if origin == "suspense_allocation":
        return SUSPENSE  # the cash was booked into Suspense when it arrived
    if origin == "wallet_apply":
        return WALLET  # paid out of a member's held balance
    if origin.startswith("wallet_apply:"):
        # paid out of one of the member's typed accounts (wallet_apply:<MemberAccountType id>)
        return member_account_code(_member_account_type_for(origin))
    if "mpesa" in origin or "stk" in origin or "ussd" in origin:
        return MPESA
    if origin == "manual_repayment":
        method = _MANUAL_METHOD.search(gl_entry.description or "")
        # SAVINGS: paid from a group member's security savings (group_lending.services.apply_to_loan).
        # PAYROLL: deducted from salary; the payroll entry credited 2300 Payroll Clearing with it.
        return {**METHOD_ACCOUNTS, "SAVINGS": GROUP_SAVINGS, "PAYROLL": PAYROLL_CLEARING}.get(
            method.group(1).upper() if method else "", CASH)
    if origin == "manual":
        # A payout recorded by hand: "Manual disbursement via MPESA …". Older entries name no method (cash).
        return METHOD_ACCOUNTS.get(manual_method(gl_entry), CASH)
    return CASH


# ─────────────────────────────────────────────────────────────────────────────
# Events
# ─────────────────────────────────────────────────────────────────────────────

def post_disbursement(gl_entry):
    loan, member = gl_entry.loan_application, gl_entry.member
    cash_out = am.q(gl_entry.amount)
    if loan is None:
        lines = [{"account": SUSPENSE, "debit": cash_out, "member": member},
                 {"account": cash_account_for(gl_entry), "credit": cash_out, "member": member}]
    else:
        ensure_components(loan)
        principal = am.q(loan.principal_amount)
        withheld = principal - cash_out
        lines = [
            {"account": PRINCIPAL, "debit": principal, "loan": loan, "member": member},
            {"account": cash_account_for(gl_entry), "credit": cash_out, "loan": loan, "member": member},
        ]
        # A top-up: part of the principal paid off the old loan instead of going out as cash.
        payoff = am.q(getattr(loan, "topup_payoff", None) or 0)
        if payoff > 0 and loan.topup_of_id:
            lines += _clear_old_loan_lines(loan.topup_of, payoff, "top-up")
            withheld -= payoff
        if withheld > 0:
            # Interest deducted upfront is interest income; the rest is fees.
            interest = min(am.q(getattr(loan, "interest_withheld", 0) or 0), withheld)
            if interest > 0:
                lines.append({"account": INTEREST, "credit": interest, "loan": loan, "member": member,
                              "memo": "Interest withheld at disbursement"})
            fees = withheld - interest
            if fees > 0:
                others = min(charges_for_others(loan)[0], fees)
                if others > 0:
                    ensure_account(FOR_OTHERS)
                    lines.append({"account": FOR_OTHERS, "credit": others, "loan": loan, "member": member,
                                  "memo": "Charges collected for others, withheld at disbursement"})
                if fees - others > 0:
                    lines.append({"account": FEE, "credit": fees - others, "loan": loan, "member": member,
                                  "memo": "Fees withheld at disbursement"})
        elif withheld < 0:
            lines.append({"account": SUSPENSE, "debit": -withheld, "loan": loan, "member": member,
                          "memo": "Paid out more than principal"})
    return post(
        date=_local_date(gl_entry.transaction_date),
        memo=f"Loan disbursement {loan.application_ref if loan else ''}".strip(),
        reference=gl_entry.mpesa_receipt or gl_entry.reference or "",
        lines=lines, source_type="disbursement", source_id=gl_entry.pk,
        branch_id=_branch_id(loan, member),
    )


def post_repayment(gl_entry, paid_override=None):
    """
    paid_override: per-installment amount_paid to treat as current (the
    history replay passes simulated state; live postings read the rows,
    which the caller has already allocated this payment to).
    """
    loan, member = gl_entry.loan_application, gl_entry.member
    amount = am.q(gl_entry.amount)
    cash = cash_account_for(gl_entry)
    date = _local_date(gl_entry.transaction_date)
    if loan is None:
        lines = [{"account": cash, "debit": amount, "member": member},
                 {"account": SUSPENSE, "credit": amount, "member": member, "memo": "Receipt not matched to a loan"}]
        return post(date=date, memo="Unallocated receipt", lines=lines, source_type="repayment",
                    source_id=gl_entry.pk, reference=gl_entry.mpesa_receipt or gl_entry.reference or "",
                    branch_id=_branch_id(None, member))

    rows = ensure_components(loan)
    target = am.paid_components(_row_state(rows, paid_override))
    posted = _posted_repayment_components(loan)
    delta = {k: target[k] - posted[k] for k in COMPONENT_ACCOUNTS}

    # If an earlier payment's posting failed, target − posted also contains
    # its share; take only up to this payment's amount (in allocation order)
    # and leave the rest for accounting_retry to post against that payment.
    if sum(delta.values(), ZERO) > amount:
        remaining = amount
        for k in am.ALLOCATION_ORDER:
            take = min(max(delta[k], ZERO), remaining)
            delta[k] = take
            remaining -= take
    overpayment = amount - sum(delta.values(), ZERO)

    # Principal reduces the receivable only as far as the loan still carries
    # one; beyond that it's a recovery (written-off loan, or an imported loan
    # whose receivable was never booked) and reduces bad-debt expense.
    receivable_left = max(_account_balance(PRINCIPAL, loan=loan), ZERO)
    to_receivable = min(delta["principal"], receivable_left) if delta["principal"] > 0 else delta["principal"]
    recovered = delta["principal"] - to_receivable

    lines = [{"account": cash, "debit": amount, "loan": loan, "member": member}]
    fee_income, fee_others = _split_fee(loan, delta["fee"], rows)
    for comp, code in COMPONENT_ACCOUNTS.items():
        credit = to_receivable if comp == "principal" else fee_income if comp == "fee" else delta[comp]
        lines.append({"account": code, "credit": credit, "loan": loan, "member": member, "memo": comp})
    if fee_others:
        ensure_account(FOR_OTHERS)
        lines.append({"account": FOR_OTHERS, "credit": fee_others, "loan": loan, "member": member,
                      "memo": "fee — collected for others"})
    if recovered:
        lines.append({"account": BAD_DEBTS, "credit": recovered, "loan": loan, "member": member,
                      "memo": "principal recovered"})
    if overpayment > 0:
        lines.append({"account": WALLET, "credit": overpayment, "loan": loan, "member": member,
                      "memo": "Overpayment held for member"})
    return post(
        date=date, memo=f"Repayment {loan.application_ref}", lines=lines, source_type="repayment",
        source_id=gl_entry.pk, reference=gl_entry.mpesa_receipt or gl_entry.reference or "",
        branch_id=_branch_id(loan, member),
    )


def post_group_savings(txn):
    """A group member's security savings in (deposit) or paid back (refund)."""
    ensure_account(GROUP_SAVINGS)
    cash = METHOD_ACCOUNTS.get((txn.method or "").upper(), CASH)
    amount = am.q(txn.amount)
    member = txn.member
    if txn.kind == "deposit":
        lines = [{"account": cash, "debit": amount, "member": member},
                 {"account": GROUP_SAVINGS, "credit": amount, "member": member}]
        memo = "Group savings deposit"
    else:
        lines = [{"account": GROUP_SAVINGS, "debit": amount, "member": member},
                 {"account": cash, "credit": amount, "member": member}]
        memo = "Group savings refund"
    return post(date=txn.date, memo=f"{memo} — {member.full_name}", lines=lines, source_type="group_savings",
                source_id=txn.pk, reference=txn.reference, branch_id=_branch_id(None, member))


def post_loan_closed(loan, date=None):
    """Clear whatever principal a closed loan still carries (discounts, rounding) to 5910."""
    left = _account_balance(PRINCIPAL, loan=loan)
    if left == 0:
        return None
    return post(
        date=date or _today(), memo=f"Close-out {loan.application_ref}",
        lines=[{"account": DISCOUNTS, "debit": left, "loan": loan, "member": loan.applicant},
               {"account": PRINCIPAL, "credit": left, "loan": loan, "member": loan.applicant}],
        source_type="loan_close", source_id=loan.pk, branch_id=_branch_id(loan),
    )


def _clear_old_loan_lines(old_loan, amount, word):
    """
    Credit lines that clear old_loan with `amount` taken from a new loan (rollover,
    top-up): its principal receivable, then as much of its unpaid penalty, fees and
    interest as `amount` covers (in that order) as income, any difference to
    Discounts & Adjustments. Credits total `amount`. A top-up that clears only
    principal + arrears leaves the interest not yet due unbooked (cash basis).
    """
    rows = ensure_components(old_loan)
    dues = {k: ZERO for k in am.ALLOCATION_ORDER}
    for r in _row_state(rows):
        for k, v in am.normalized_dues(r["amount_due"], r["penalty"], r["components"]).items():
            dues[k] += v
    paid = am.paid_components(_row_state(rows))
    unpaid = {k: dues[k] - paid[k] for k in am.ALLOCATION_ORDER}

    old_receivable = _account_balance(PRINCIPAL, loan=old_loan)
    left = max(am.q(amount) - old_receivable, ZERO)
    taken = {}
    for comp in ("penalty", "fee", "interest"):
        taken[comp] = min(max(unpaid[comp], ZERO), left)
        left -= taken[comp]
    lines = [
        {"account": PRINCIPAL, "credit": old_receivable, "loan": old_loan, "member": old_loan.applicant},
        {"account": INTEREST, "credit": taken["interest"], "loan": old_loan, "memo": f"Interest capitalised on {word}"},
        {"account": FEE, "credit": taken["fee"], "loan": old_loan, "memo": f"Fees capitalised on {word}"},
        {"account": PENALTY, "credit": taken["penalty"], "loan": old_loan, "memo": f"Penalty capitalised on {word}"},
    ]
    residual = am.q(amount) - old_receivable - taken["interest"] - taken["fee"] - taken["penalty"]
    lines.append({"account": DISCOUNTS, "credit": residual, "loan": old_loan, "memo": f"{word.capitalize()} rounding"})
    return lines


def post_rollover(old_loan, new_loan, date=None):
    new_principal = am.q(new_loan.principal_amount)
    lines = [{"account": PRINCIPAL, "debit": new_principal, "loan": new_loan, "member": new_loan.applicant}]
    lines += _clear_old_loan_lines(old_loan, new_principal, "rollover")
    return post(
        date=date or _today(), memo=f"Rollover {old_loan.application_ref} → {new_loan.application_ref}",
        lines=lines, source_type="rollover", source_id=new_loan.pk, branch_id=_branch_id(new_loan),
    )


def post_write_off(loan):
    """Move the principal a written-off loan still carries from receivable to bad debts."""
    left = _account_balance(PRINCIPAL, loan=loan)
    if left == 0:
        return None
    return post(
        date=loan.written_off_on or _today(), memo=f"Write-off {loan.application_ref}",
        lines=[{"account": BAD_DEBTS, "debit": left, "loan": loan, "member": loan.applicant},
               {"account": PRINCIPAL, "credit": left, "loan": loan, "member": loan.applicant}],
        source_type="write_off", source_id=loan.pk, branch_id=_branch_id(loan),
    )


def expense_account(category) -> Account:
    acct = Account.objects.filter(expense_category=category).first()
    if acct:
        return acct
    used = set(Account.objects.filter(type=Account.Type.EXPENSE).values_list("code", flat=True))
    code = next(str(c) for c in range(*EXPENSE_CODE_RANGE) if str(c) not in used)
    return Account.objects.create(code=code, name=category.name[:120], type=Account.Type.EXPENSE,
                                  expense_category=category, description="Expense category")


def post_expense(expense):
    if not expense.approved:
        return None
    acct = expense_account(expense.category)
    return post(
        date=expense.incurred_on, memo=f"Expense: {expense.category.name}"[:255],
        lines=[{"account": acct, "debit": expense.amount}, {"account": CASH, "credit": expense.amount}],
        source_type="expense", source_id=expense.pk, branch_id=expense.branch_id,
    )


def reverse_source(source_type, source_id, memo=None):
    entry = JournalEntry.objects.filter(source_type=source_type, source_id=str(source_id),
                                        is_reversed=False, reversal_of__isnull=True).first()
    return reverse(entry, memo=memo) if entry else None


# ─────────────────────────────────────────────────────────────────────────────
# Hooks — called from the money paths. No-ops while accounting is off.
# ─────────────────────────────────────────────────────────────────────────────

def hook_disbursement(gl_entry):
    if is_enabled():
        _guarded("disbursement", gl_entry.pk, post_disbursement, gl_entry)


def hook_repayment(gl_entry):
    if not is_enabled():
        return
    _guarded("repayment", gl_entry.pk, post_repayment, gl_entry)
    loan = gl_entry.loan_application
    if loan is not None:
        loan.refresh_from_db(fields=["loan_status"])
        if loan.loan_status == loan.LoanStatus.CLOSED:
            _guarded("loan_close", loan.pk, post_loan_closed, loan, _local_date(gl_entry.transaction_date))


def hook_rollover(old_loan, new_loan):
    if is_enabled():
        _guarded("rollover", new_loan.pk, post_rollover, old_loan, new_loan)


def hook_write_off(loan):
    if is_enabled():
        _guarded("write_off", loan.pk, post_write_off, loan)


def hook_expense_saved(expense):
    """Approved expense created/edited: (re)post it. Unapproved: make sure nothing is posted."""
    if not is_enabled():
        return

    def repost():
        reverse_source("expense", expense.pk, memo="Expense edited")
        return post_expense(expense)
    _guarded("expense", expense.pk, repost)


def hook_expense_deleted(expense_id):
    if is_enabled():
        _guarded("expense", expense_id, reverse_source, "expense", expense_id, "Expense deleted")


def new_manual_source_id():
    return uuid.uuid4().hex


# ─────────────────────────────────────────────────────────────────────────────
# Staff-entered entries (manual journals, transfers, capital)
# ─────────────────────────────────────────────────────────────────────────────

# Entry types staff create by hand — the only ones they may reverse. Automatic
# postings are corrected at their source (the repayment, expense…), or the
# books would drift from the loans.
STAFF_SOURCES = ("manual", "transfer", "capital")


class EntryError(ValueError):
    """Invalid staff-entered entry — the message is shown to the user."""


def _active_account(code):
    acct = Account.objects.filter(code=code).first()
    if acct is None:
        raise EntryError(f"Account {code} doesn't exist.")
    if not acct.is_active:
        raise EntryError(f"Account {code} {acct.name} is inactive.")
    return acct


def _positive(amount, label="Amount"):
    value = am.q(amount)
    if value <= 0:
        raise EntryError(f"{label} must be greater than zero.")
    return value


def post_manual_entry(*, date, memo, lines, reference="", branch_id=None, created_by=None):
    """
    lines: [{"account": code, "debit": x, "credit": y, "memo": ""}], each line one-sided.
    Must balance and touch at least two lines.
    """
    if not memo or not memo.strip():
        raise EntryError("Give the entry a description.")
    clean = []
    for i, line in enumerate(lines, start=1):
        debit, credit = am.q(line.get("debit")), am.q(line.get("credit"))
        if debit < 0 or credit < 0:
            raise EntryError(f"Line {i}: amounts can't be negative.")
        if debit and credit:
            raise EntryError(f"Line {i}: use either debit or credit, not both.")
        if not debit and not credit:
            continue
        clean.append({"account": _active_account(line.get("account")), "debit": debit, "credit": credit,
                      "memo": (line.get("memo") or "")[:255]})
    if len(clean) < 2:
        raise EntryError("A journal entry needs at least two lines with amounts.")
    total_dr = sum((l["debit"] for l in clean), ZERO)
    total_cr = sum((l["credit"] for l in clean), ZERO)
    if total_dr != total_cr:
        raise EntryError(f"Debits ({total_dr:,.2f}) and credits ({total_cr:,.2f}) must be equal.")
    return post(date=date, memo=memo.strip(), lines=clean, source_type="manual", source_id=new_manual_source_id(),
                reference=reference, branch_id=branch_id, created_by=created_by)


def post_transfer(*, date, from_code, to_code, amount, memo="", reference="", branch_id=None, created_by=None):
    src, dst = _active_account(from_code), _active_account(to_code)
    if not (src.is_cash and dst.is_cash):
        raise EntryError("Transfers are between cash, mobile money and bank accounts only.")
    if src.pk == dst.pk:
        raise EntryError("Choose two different accounts.")
    amount = _positive(amount)
    return post(
        date=date, memo=memo.strip() or f"Transfer {src.name} → {dst.name}",
        lines=[{"account": dst, "debit": amount}, {"account": src, "credit": amount}],
        source_type="transfer", source_id=new_manual_source_id(), reference=reference,
        branch_id=branch_id, created_by=created_by,
    )


def post_capital(*, date, cash_code, amount, kind="capital", memo="", reference="", branch_id=None, created_by=None):
    """kind 'capital' = owner puts money in (Dr cash, Cr 3010); 'drawing' = owner takes money out."""
    cash = _active_account(cash_code)
    if not cash.is_cash:
        raise EntryError("Choose a cash, mobile money or bank account.")
    amount = _positive(amount)
    if kind == "capital":
        lines, default_memo = [{"account": cash, "debit": amount}, {"account": "3010", "credit": amount}], "Capital introduced"
    elif kind == "drawing":
        lines, default_memo = [{"account": "3010", "debit": amount}, {"account": cash, "credit": amount}], "Owner drawing"
    else:
        raise EntryError("Unknown capital movement.")
    return post(date=date, memo=memo.strip() or default_memo, lines=lines, source_type="capital",
                source_id=new_manual_source_id(), reference=reference, branch_id=branch_id, created_by=created_by)


def reverse_staff_entry(entry, *, created_by=None, memo=None, on_original_date=False):
    """
    on_original_date: date the reversal the same day as the entry, so the pair
    cancels in every report for every period: the entry is, in effect, deleted.
    Otherwise the reversal is dated today (a correction made now).
    """
    if entry.source_type not in STAFF_SOURCES:
        raise EntryError("Automatic entries can't be reversed here — correct the repayment, expense or loan instead.")
    if entry.reversal_of_id:
        raise EntryError("This entry is itself a reversal.")
    if entry.is_reversed:
        raise EntryError("This entry has already been reversed.")
    return reverse(entry, date=entry.date if on_original_date else None, memo=memo, created_by=created_by)


def replace_staff_entry(entry, *, date, memo, lines, reference="", branch_id=None, created_by=None):
    """Edit a staff entry: delete it (reversal on its own date) and post the corrected one, all or nothing."""
    with transaction.atomic():
        reverse_staff_entry(entry, created_by=created_by, on_original_date=True,
                            memo=f"Edited: {entry.memo}"[:255])
        return post_manual_entry(date=date, memo=memo, lines=lines, reference=reference,
                                 branch_id=branch_id, created_by=created_by)


# ── Chart of accounts maintenance ─────────────────────────────────────────────

_CODE = re.compile(r"^[0-9]{3,10}$")


def create_account(*, code, name, type, description="", is_cash=False):
    code, name = (code or "").strip(), (name or "").strip()
    if not _CODE.match(code):
        raise EntryError("Code must be 3–10 digits, e.g. 1031.")
    if Account.objects.filter(code=code).exists():
        raise EntryError(f"Code {code} is already used.")
    if not name:
        raise EntryError("Give the account a name.")
    if type not in Account.Type.values:
        raise EntryError("Choose an account type.")
    if is_cash and type != Account.Type.ASSET:
        raise EntryError("Only asset accounts can be cash/bank accounts.")
    return Account.objects.create(code=code, name=name[:120], type=type, description=(description or "")[:255],
                                  is_cash=bool(is_cash))


def update_account(acct, *, name=None, description=None, is_active=None):
    if acct.is_system and (name is not None or is_active is not None):
        raise EntryError("System accounts can't be renamed or deactivated — only their description can change.")
    if name is not None:
        if not name.strip():
            raise EntryError("Give the account a name.")
        acct.name = name.strip()[:120]
    if description is not None:
        acct.description = description[:255]
    if is_active is not None:
        acct.is_active = bool(is_active)
    acct.save()
    return acct


def delete_account(acct):
    """Delete an unused custom account; one with history is deactivated instead. Returns 'deleted' | 'deactivated'."""
    if acct.is_system:
        raise EntryError("System accounts can't be deleted.")
    if acct.lines.exists() or acct.children.exists():
        acct.is_active = False
        acct.save(update_fields=["is_active"])
        return "deactivated"
    acct.delete()
    return "deleted"


def next_code(prefix_start, prefix_end):
    used = set(Account.objects.values_list("code", flat=True))
    return next((str(c) for c in range(prefix_start, prefix_end) if str(c) not in used), None)


# ── Failed automatic postings ─────────────────────────────────────────────────

def retry_failed_postings():
    """
    Post again every automatic posting that failed (PostingFailure). Postings are
    idempotent per source, so one that has since gone through is harmless.
    Returns (posted, still_failing) where still_failing is [(failure, message)].
    """
    from django.utils import timezone
    from expenses.models import Expense
    from finance.models.general_ledger import GeneralLedger
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_rollover import LoanRollover

    def retry(f):
        if f.source_type == "disbursement":
            post_disbursement(GeneralLedger.objects.get(pk=f.source_id))
        elif f.source_type == "repayment":
            post_repayment(GeneralLedger.objects.get(pk=f.source_id))
        elif f.source_type == "write_off":
            post_write_off(LoanApplication.objects.get(pk=f.source_id))
        elif f.source_type == "loan_close":
            post_loan_closed(LoanApplication.objects.get(pk=f.source_id))
        elif f.source_type == "rollover":
            r = LoanRollover.objects.get(new_loan_id=f.source_id)
            post_rollover(r.original_loan, r.new_loan)
        elif f.source_type == "expense":
            expense = Expense.objects.filter(pk=f.source_id).first()
            reverse_source("expense", f.source_id, memo="Expense re-posted")
            if expense is not None:
                post_expense(expense)
        elif f.source_type == "payroll":
            from payroll.models import PayrollRun
            from payroll.services.payroll_service import post_payroll
            post_payroll(PayrollRun.objects.get(pk=f.source_id))
        else:
            raise ValueError(f"unknown entry type {f.source_type}")

    posted, failing = 0, []
    for f in PostingFailure.objects.filter(resolved_at__isnull=True).order_by("created_at"):
        try:
            with transaction.atomic():
                retry(f)
                f.resolved_at = timezone.now()
                f.save(update_fields=["resolved_at"])
            posted += 1
        except Exception as exc:  # noqa: BLE001 — reported back, the rest still run
            failing.append((f, str(exc)))
    return posted, failing
