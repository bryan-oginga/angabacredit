"""
The one-time registration (acquisition) fee — Settings → Financial.

Two ways a client can pay it (FinancialSettings.registration_fee_collection):

  upfront   Before activation. Staff record the payment (amount, method,
            receipt) or a paybill payment from the pending client matches it
            automatically. Each payment is an OtherIncome row in the
            "Registration fees" category, linked to the client:
                Dr  M-Pesa / Bank / Cash (or Suspense, for an unmatched payment)
                Cr  Registration fees (its own income account)
            so it's on the Other income page, the P&L and the client's fees.

  loan      Through the client's first loan. The client can be activated with
            the fee owing; the first loan priced for them carries it as an
            extra_fees entry {"source": "registration"} (loans.services.extra_fees):
            deducted from the payout on a net-payout product when the setting
            says so, otherwise added to what they repay — with the first
            installment or spread (setting). From there it's a fee like any
            other: withheld fees are booked at disbursement, repaid ones as Fee
            Income when collected. Only that one loan carries it
            (Member.registration_fee_loan).

  either    Staff choose per client at registration (Member.registration_fee_mode).

registration_fee_paid stays the switch activation reads; this module sets it.

Two optional rules for upfront fees (Settings → Financial):
  registration_fee_after_kyc    no fee — by hand or by paybill — until KYC is verified
  activate_on_registration_fee  the payment that clears the fee activates the client
                                (when nothing else blocks it), so the person who takes
                                the fee is the one who brings the client on
"""
import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

logger = logging.getLogger("members.registration_fee")

ZERO = Decimal("0.00")
SOURCE = "registration"
CATEGORY_NAME = "Registration fees"
FEE_NAME = "Registration fee"
METHODS = ("MPESA", "AIRTEL", "BANK", "CASH")
# A loan in these states never went out — it gives the fee back for the next loan.
DEAD = ("Rejected",)
WAITING = ("Pending", "Approved", "Disbursement_Failed")


def _q(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


def _settings():
    from settings.models.financial_settings import FinancialSettings
    return FinancialSettings.objects.filter(pk=1).first() or FinancialSettings.objects.order_by("pk").first()


def amount_due():
    """The fee, or None when there isn't one (switched off, or 0)."""
    fs = _settings()
    if fs is None or not fs.registration_fee_enabled:
        return None
    amount = _q(fs.membership_registration_fee)
    return amount if amount > 0 else None


def collection():
    fs = _settings()
    return (fs.registration_fee_collection if fs else "") or "upfront"


def _flag(name) -> bool:
    fs = _settings()
    return bool(fs and getattr(fs, name, False))


def after_kyc() -> bool:
    return _flag("registration_fee_after_kyc")


def activates() -> bool:
    return _flag("activate_on_registration_fee")


def waiting_for_kyc(member) -> bool:
    """The fee can't be taken yet: the organization takes it only after KYC is verified."""
    return after_kyc() and not member.is_kyc_verified


def mode_for(member) -> str:
    """How this client pays: 'upfront' or 'loan'."""
    allowed = collection()
    if allowed == "loan":
        return "loan"
    if allowed == "upfront":
        return "upfront"
    return member.registration_fee_mode or "upfront"


def validate_mode(value):
    """A mode staff picked at registration / on update → '' | 'upfront' | 'loan'."""
    value = (value or "").strip().lower()
    if value not in ("", "upfront", "loan"):
        raise ValidationError("Choose how the registration fee is paid: upfront or through the first loan.")
    if value == "loan" and collection() == "upfront":
        raise ValidationError("Settings → Financial only allows the registration fee to be paid upfront.")
    return value


# ─────────────────────────────────────────────────────────────────────────────
# Upfront payments
# ─────────────────────────────────────────────────────────────────────────────

def _category():
    from expenses.models import IncomeCategory
    cat = IncomeCategory.objects.filter(name__iexact=CATEGORY_NAME).order_by("pk").first()
    return cat or IncomeCategory.objects.create(
        name=CATEGORY_NAME, description="One-time client registration fees (recorded from the client's profile)")


def payments(member):
    from expenses.models import OtherIncome
    return OtherIncome.objects.filter(member=member, category__name__iexact=CATEGORY_NAME)


def received(member) -> Decimal:
    return _q(payments(member).aggregate(s=Sum("amount"))["s"])


def _receipt_source(receipt):
    """
    (c2b, suspense_item) for an M-Pesa receipt staff typed, so money that's
    already in the books isn't counted again. Raises when the payment was
    already credited somewhere else.
    """
    if not receipt:
        return None, None
    from expenses.models import OtherIncome
    from finance.models.reconciliation import SuspenseItem
    if OtherIncome.objects.filter(reference__iexact=receipt, member__isnull=False).exists():
        raise ValidationError(f"Receipt {receipt} is already recorded as a registration fee.")
    item = SuspenseItem.objects.filter(receipt__iexact=receipt).order_by("-pk").first()
    if item is not None:
        if item.status != SuspenseItem.Status.OPEN:
            raise ValidationError(f"Receipt {receipt} is on Unmatched payments but already allocated or refunded.")
        return item.c2b_transaction, item
    from finance.models.c2b_transactions import MpesaC2BTransaction
    if MpesaC2BTransaction.objects.filter(trans_id__iexact=receipt).exists():
        raise ValidationError(
            f"Paybill payment {receipt} was already credited (to a loan or account). "
            "Reverse it there first, or record the fee with a different receipt.")
    return None, None


def record_payment(member, amount=None, *, method="MPESA", receipt="", received_on=None,
                   recorded_by="", c2b=None, suspense_item=None, note=""):
    """
    Money received for `member`'s registration fee → an OtherIncome row,
    posted to the books. Marks the fee paid once the full fee is in.
    """
    from expenses.models import OtherIncome
    from expenses.services import other_income

    due = amount_due()
    if due is None:
        raise ValidationError("There's no registration fee — it's switched off in Settings → Financial.")
    if member.registration_fee_paid:
        raise ValidationError("This client's registration fee is already paid.")
    if waiting_for_kyc(member):
        raise ValidationError("Verify this client's KYC first — the registration fee is taken only after KYC.")
    if mode_for(member) == "loan" and member.registration_fee_loan_id and _loan_live(member.registration_fee_loan):
        raise ValidationError("This client's fee is being taken through their loan "
                              f"{member.registration_fee_loan.application_ref}.")
    outstanding = max(due - received(member), ZERO)
    amount = _q(amount) if amount not in (None, "") else outstanding
    if amount <= 0:
        raise ValidationError("The amount must be more than zero.")
    if amount > outstanding:
        raise ValidationError(f"That's more than the {outstanding:,.2f} still owed on the registration fee.")
    method = (method or "MPESA").upper()
    if method not in METHODS:
        raise ValidationError("Choose mobile money, bank or cash.")
    receipt = (receipt or "").strip()[:100]
    if c2b is None and suspense_item is None:
        c2b, suspense_item = _receipt_source(receipt)

    with transaction.atomic():
        if suspense_item is not None:
            from finance.models.reconciliation import SuspenseItem
            SuspenseItem.objects.filter(pk=suspense_item.pk).update(
                status=SuspenseItem.Status.ALLOCATED, allocated_member=member, resolved_at=timezone.now(),
                resolution_note=f"Registration fee — {member.membership_number or member.pk}",
            )
        income = OtherIncome.objects.create(
            category=_category(), amount=amount,
            received_on=received_on or timezone.localdate(),
            received_into=method, reference=receipt,
            description=(note or f"Registration fee — {member.full_name} ({member.membership_number})")[:500],
            recorded_by=(recorded_by or "")[:150], branch_id=getattr(member.tenant_user, "branch_id", None),
            member=member, c2b_transaction=c2b, suspense_item=suspense_item,
        )
        other_income.saved(income)
        fields = []
        if received(member) >= due:
            member.registration_fee_paid = True
            fields.append("registration_fee_paid")
        if member.registration_fee_mode != "upfront" and collection() != "loan":
            member.registration_fee_mode = "upfront"
            fields.append("registration_fee_mode")
        if fields:
            member.save(update_fields=fields)
        if member.registration_fee_paid:
            activate_if_due(member)
    logger.info("[RegistrationFee] member=%s %s via %s (%s)", member.pk, amount, method, receipt or "no receipt")
    return income


def activate_if_due(member) -> bool:
    """
    activate_on_registration_fee: the fee is paid — activate the client and
    send their login, unless something else (KYC, missing details) still
    blocks it; then staff activate them by hand as before. True → activated.
    """
    if member.is_activated or not activates():
        return False
    from members.services.member_activation_service import MemberActivationService, activation_blockers
    if activation_blockers(member):
        return False
    from django.db import connection
    try:
        with transaction.atomic():   # a failure here never loses the payment
            result = MemberActivationService.activate(member)
    except Exception:
        logger.exception("[RegistrationFee] member=%s paid but couldn't be activated", member.pk)
        member.refresh_from_db(fields=["is_activated", "activated_at"])
        return False
    schema, password = connection.schema_name, result["temp_password"]

    def notify():
        from members.tasks.activation_notification import send_activation_notifications
        send_activation_notifications.apply_async(args=[member.pk, schema],
                                                  kwargs={"temp_password": password}, countdown=2)
    transaction.on_commit(notify)
    logger.info("[RegistrationFee] member=%s activated on payment", member.pk)
    return True


def recheck(member):
    """After a payment was edited or deleted: paid only while the full fee is in."""
    due = amount_due()
    if due is None or mode_for(member) == "loan":
        return
    paid = received(member) >= due
    if paid != member.registration_fee_paid:
        type(member).objects.filter(pk=member.pk).update(registration_fee_paid=paid)
        member.registration_fee_paid = paid


def reopen_suspense(suspense_id):
    if not suspense_id:
        return
    from finance.models.reconciliation import SuspenseItem
    SuspenseItem.objects.filter(pk=suspense_id).update(
        status=SuspenseItem.Status.OPEN, allocated_member=None, resolved_at=None,
        resolution_note="Registration fee payment deleted — back on Unmatched payments")


def match_c2b(c2b_tx) -> bool:
    """
    A paybill payment that matched no open loan: if it's from a client still
    waiting for activation whose registration fee is owed upfront, record it
    as the fee. True → recorded. Never takes more than what's owed.
    """
    from loans.services.repayment_allocation import member_for_payment
    due = amount_due()
    if due is None:
        return False
    member, _how = member_for_payment(c2b_tx.bill_ref_number, c2b_tx.msisdn)
    if member is None or member.is_activated or member.registration_fee_paid or mode_for(member) != "upfront":
        return False
    if waiting_for_kyc(member):
        return False   # stays on Unmatched until KYC is verified
    outstanding = max(due - received(member), ZERO)
    if _q(c2b_tx.trans_amount) != outstanding:
        return False   # a different amount — leave it on Unmatched for staff to look at
    record_payment(member, outstanding, method="MPESA", receipt=c2b_tx.trans_id,
                   received_on=timezone.localdate(getattr(c2b_tx, "trans_time", None) or timezone.now()),
                   recorded_by="Paybill", c2b=c2b_tx)
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Through a loan
# ─────────────────────────────────────────────────────────────────────────────

def _loan_live(loan) -> bool:
    return loan is not None and loan.loan_status not in DEAD


def owes_through_loan(member) -> bool:
    return (amount_due() is not None and not member.registration_fee_paid
            and mode_for(member) == "loan")


def loan_entry(loan, skip=False):
    """
    The extra_fees entry for `loan` (unpriced), or None. A loan that already
    carries the fee keeps it on every re-pricing; otherwise only the client's
    first live loan picks it up.
    """
    member = getattr(loan, "applicant", None)
    if member is None:
        return None
    existing = next((f for f in (loan.extra_fees or []) if f.get("source") == SOURCE), None)
    carried = loan.pk and member.registration_fee_loan_id == loan.pk
    if existing and loan.loan_status not in WAITING:
        return existing   # out the door — what was charged stays charged
    if skip or not owes_through_loan(member):
        return None
    if not carried and member.registration_fee_loan_id and _loan_live(member.registration_fee_loan):
        return None   # another loan carries it
    if not carried and _had_a_loan(member, loan):
        # Only a client's FIRST loan carries it — existing clients who already
        # borrowed (e.g. before the fee was tracked) are never charged it later.
        return None
    fs = _settings()
    return {
        "name": FEE_NAME, "type": "fixed", "value": str(amount_due()),
        "deduct": fs.registration_fee_loan_recovery == "deduct",
        "source": SOURCE, "placement": fs.registration_fee_loan_placement or "first",
    }


def _had_a_loan(member, loan=None) -> bool:
    """Has the client had any other loan paid out?"""
    from loans.models.loan_application import LoanApplication
    qs = LoanApplication.objects.filter(applicant=member).exclude(loan_status__in=WAITING + DEAD + ("Disbursing",))
    if loan is not None and loan.pk:
        qs = qs.exclude(pk=loan.pk)
    return qs.exists()


def with_registration_fee(fees, loan):
    """The loan's charges with the registration fee entry rebuilt (or dropped)."""
    fees = fees or []
    skip = any(f.get("source") == SOURCE and f.get("skip") for f in fees)
    own = [f for f in fees if f.get("source") != SOURCE]
    entry = loan_entry(loan, skip=skip)
    if entry is None:
        return own + ([{"source": SOURCE, "skip": True}] if skip and owes_through_loan(loan.applicant) else [])
    return own + [entry]


def claim(loan):
    """After the loan is saved: if it carries the fee, it's the client's fee loan."""
    member = loan.applicant
    carries = any(f.get("source") == SOURCE and f.get("amount") for f in (loan.extra_fees or []))
    if carries and member.registration_fee_loan_id != loan.pk:
        type(member).objects.filter(pk=member.pk).update(registration_fee_loan=loan)
        member.registration_fee_loan_id = loan.pk
    elif not carries and member.registration_fee_loan_id == loan.pk and loan.loan_status in WAITING:
        type(member).objects.filter(pk=member.pk).update(registration_fee_loan=None)
        member.registration_fee_loan_id = None


def _entry(loan):
    return next((f for f in (loan.extra_fees or []) if f.get("source") == SOURCE and f.get("amount")), None)


def on_disbursed(loan):
    """A loan went out: a fee withheld from the payout is paid now."""
    entry = _entry(loan)
    if entry is None:
        return
    member = loan.applicant
    fields = {"registration_fee_loan": loan}
    if entry.get("deduct"):
        fields["registration_fee_paid"] = True
    type(member).objects.filter(pk=member.pk).update(**fields)


def sync(member):
    """
    A fee carried in a loan's repayments counts as paid once it's collected:
    the first installment paid (fee placed there), or the loan cleared.
    """
    loan = member.registration_fee_loan if member.registration_fee_loan_id else None
    if member.registration_fee_paid or loan is None:
        return
    entry = _entry(loan)
    if entry is None:
        return
    paid = loan.loan_status == "Closed"
    if not paid and entry.get("placement", "first") == "first" and not entry.get("deduct"):
        first = loan.repayment_schedule.exclude(row_type="penalty").order_by("due_date", "installment_number").first()
        paid = bool(first and first.is_paid)
    if paid:
        type(member).objects.filter(pk=member.pk).update(registration_fee_paid=True)
        member.registration_fee_paid = True


def status(member):
    """What the client's profile shows about the fee, or None when there's no fee."""
    due = amount_due()
    if due is None:
        return None
    sync(member)
    loan = member.registration_fee_loan if member.registration_fee_loan_id else None
    entry = _entry(loan) if loan else None
    got = received(member)
    if member.registration_fee_paid:
        state = "paid"
    elif mode_for(member) == "loan" and entry and _loan_live(loan):
        state = "in_loan"
    elif mode_for(member) == "loan" and not _had_a_loan(member):
        state = "owing_loan"
    else:
        state = "unpaid"
    return {
        "amount": str(due),
        "state": state,                     # paid | unpaid | owing_loan | in_loan
        "mode": mode_for(member),
        "collection": collection(),
        "waiting_for_kyc": state == "unpaid" and waiting_for_kyc(member),
        "activates": activates() and not member.is_activated,
        "received": str(got),
        "outstanding": str(max(due - got, ZERO)) if state == "unpaid" else "0.00",
        "loan": ({"id": loan.pk, "ref": loan.application_ref, "deducted": bool(entry.get("deduct")),
                  "placement": entry.get("placement", "first")} if entry and _loan_live(loan) else None),
        "payments": [
            {"id": p.id, "amount": str(p.amount), "method": p.received_into, "receipt": p.reference,
             "received_on": p.received_on.isoformat(), "recorded_by": p.recorded_by}
            for p in payments(member).order_by("received_on", "id")
        ],
    }
