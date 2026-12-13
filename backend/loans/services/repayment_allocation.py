# loans/services/repayment_allocation.py
"""
Which loan a payment goes to when a client has several open loans, and
where the rest goes once that loan is paid off.

  - A payment that names its loan (paybill account = the loan ref, e.g.
    LN26006) goes to that loan.
  - One that only names the client (account = national ID) goes to the
    first of their open loans in the organisation's repayment order
    (Settings → Governance: newest / oldest / most overdue first).
  - Spill-over (off by default): what's left after a loan is paid off goes to
    the client's other open loans in the same order, and only what's left
    after all of them goes to their balance (wallet). Each loan gets its own
    ledger entry; the first keeps the M-Pesa receipt, the others get
    "<receipt>-2", "-3"… (one entry per receipt and type is enforced).

Callers allocate to the first loan as before, pass the overpayment to
spill_over(), record the first loan's ledger entry for amount − spilled and
credit only the leftover to the wallet.
"""
import hashlib
import logging
import re
from decimal import Decimal

from django.db.models import F, Min, Q

from loans.models.loan_application import LoanApplication
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger(__name__)

ZERO = Decimal("0.00")
OPEN_STATUSES = (LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE)


def _governance():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first()


def ordered_open_loans(member, exclude=()):
    """The member's open loans in the organisation's repayment order."""
    from settings.models.governance_settings import GovernanceSettings
    Order = GovernanceSettings.RepaymentOrder
    gov = _governance()
    order = gov.repayment_allocation_order if gov else Order.NEWEST

    qs = LoanApplication.objects.filter(applicant=member, loan_status__in=OPEN_STATUSES).exclude(pk__in=exclude)
    if order == Order.OLDEST:
        return qs.order_by("disbursement_date", "application_date", "pk")
    if order == Order.MOST_OVERDUE:
        # Earliest unpaid installment first; loans with nothing unpaid last.
        return qs.annotate(
            next_due=Min("repayment_schedule__due_date", filter=Q(repayment_schedule__is_paid=False)),
        ).order_by(F("next_due").asc(nulls_last=True), "disbursement_date", "pk")
    return qs.order_by("-disbursement_date", "-application_date", "-pk")


def open_loan_by_reference(reference):
    """The open loan whose ref is `reference` (case-insensitive), or None."""
    reference = (reference or "").strip()
    if not reference:
        return None
    return LoanApplication.objects.filter(application_ref__iexact=reference, loan_status__in=OPEN_STATUSES).first()


def open_loan_by_id_number(id_number):
    """
    The first open loan, in repayment order, of the member whose national ID
    is `id_number` (case-insensitive, spaces ignored) — or None. A payment
    carrying only the ID doesn't say which loan it's for; clients who want a
    specific loan pay with the loan ref instead. Two members sharing the ID
    → None (staff decide in Reconciliation).
    """
    member = _only(_members_by_id_number(id_number), "id_number", id_number)
    return ordered_open_loans(member).first() if member else None


# ─────────────────────────────────────────────────────────────────────────────
# Payment → member → loan
#
# A paybill payment names its payer two ways: what they typed as the account
# (BillRefNumber) and the number they paid from (MSISDN). Tried in order:
#
#   1. account = loan ref (LN26006)              → that loan
#   2. account = national ID, alone or with a short tag (22835019LN) → member
#   3. account = membership number (PR0012)      → member
#   4. account = a phone number (0712…, 0112…, 254…, +254…) → member
#      (Kenyan formats — Safaricom paybills are Kenyan)
#   5. account = one of the organisation's custom formats ({id}#REPO, LN-{id}…)
#                → that member (or, with {loan}, that loan)
#   6. MSISDN  = the payer's number, or Safaricom's SHA-256 hash of it → member
#
# Steps 1–4 each run only if the organisation has that format switched on
# (Settings → Payments; all on by default) — see loans.services.payment_accounts.
#
# A member match pays the first of their open loans in repayment order. A step
# that fits more than one member stops there — the payment is left for staff
# rather than guessed. A member with no open loan also stops there.
# ─────────────────────────────────────────────────────────────────────────────

_NON_DIGITS = re.compile(r"\D")
_SHA256_HEX = re.compile(r"^[0-9a-fA-F]{64}$")
# An ID number (5–12 digits) followed by a short tag of letters/punctuation: "LN", "l.n", "-".
_ID_WITH_TAG = re.compile(r"^(\d{5,12})[\W_]*(?:[A-Za-z][\W_]*){0,3}$")


def _clean(text):
    return "".join((text or "").split())


def _only(qs, field, value):
    """The single member in qs, or None when there's none or more than one."""
    found = list(qs[:2])
    if len(found) > 1:
        logger.warning("[Allocation] Several members match %s=%s — left for reconciliation", field, value)
        return None
    return found[0] if found else None


def _members_by_id_number(id_number):
    from members.models import Member
    id_number = _clean(id_number)
    if not id_number:
        return Member.objects.none()
    return Member.objects.filter(id_number__iexact=id_number)


def phone_from_reference(reference):
    """
    The 9 subscriber digits if `reference` is written as a phone number
    (0712345678, 0112345678, 254712345678, +254712345678 — optionally with a
    short letter tag after it, e.g. 0712345678LN), else None.

    A bare 9-digit number is NOT treated as a phone — that's what a Maisha
    Namba ID looks like.
    """
    text = _clean(reference)
    # A phone with a short letter tag after it — "0712345678LN", "0712345678-ln"
    # (how some lenders' previous systems told clients to pay) — is still that phone.
    tagged = re.fullmatch(r"(\+?\d{9,12})[-_.#/]?[A-Za-z]{1,4}", text)
    if tagged:
        text = tagged.group(1)
    digits = _NON_DIGITS.sub("", text)
    if not digits or not re.fullmatch(r"\+?\d+", text):
        return None
    if len(digits) == 10 and digits[0] == "0":
        return digits[1:]
    if len(digits) == 12 and digits.startswith("254"):
        return digits[3:]
    return None


def _members_by_phone_digits(nine):
    from members.models import Member
    return Member.objects.filter(tenant_user__phone_number__endswith=nine)


def msisdn_is_hashed(msisdn):
    return bool(_SHA256_HEX.match(_clean(msisdn)))


def _phone_hashes(phone):
    """Hashes Safaricom may have sent for this phone — the forms its number is written in."""
    digits = _NON_DIGITS.sub("", phone or "")
    if len(digits) < 9:
        return set()
    nine = digits[-9:]
    return {hashlib.sha256(form.encode()).hexdigest() for form in (f"254{nine}", f"+254{nine}", f"0{nine}")}


def members_by_msisdn(msisdn, limit=2):
    """Members whose phone is the MSISDN — a real number, or its SHA-256 hash."""
    from members.models import Member
    msisdn = _clean(msisdn)
    if not msisdn:
        return []
    if msisdn_is_hashed(msisdn):
        # The hash can't be reversed, so hash every member's phone and compare.
        # No stored column: it can't go stale whichever way a phone is changed.
        target = msisdn.lower()
        pks = [pk for pk, phone in Member.objects.values_list("pk", "tenant_user__phone_number")
               if target in _phone_hashes(phone)]
        return list(Member.objects.filter(pk__in=pks)[:limit])
    digits = _NON_DIGITS.sub("", msisdn)
    if len(digits) < 9:
        return []
    return list(_members_by_phone_digits(digits[-9:])[:limit])


_AMBIGUOUS = object()


def _custom_match(ref, templates):
    """
    (member, loan, how) for the first custom format `ref` fits whose parts all
    name a client; (None, None, how) when its parts name different clients or
    one part fits several; (None, None, None) when no format fits.
    """
    from loans.services.payment_accounts import match_template
    from members.models import Member

    for template in templates:
        values = match_template(template, ref)
        if not values:
            continue
        members, loan, resolved = set(), None, True
        for name, value in values.items():
            if name == "loan":
                loan = open_loan_by_reference(value)
                found = loan.applicant if loan else None
            elif name == "id":
                qs = _members_by_id_number(value)
                found = _only(qs, "id_number", value) if qs.exists() else None
                found = _AMBIGUOUS if found is None and qs.exists() else found
            elif name == "member":
                qs = Member.objects.filter(membership_number__iexact=value)
                found = _only(qs, "membership_number", value) if qs.exists() else None
                found = _AMBIGUOUS if found is None and qs.exists() else found
            else:   # phone
                nine = phone_from_reference(value)
                qs = _members_by_phone_digits(nine) if nine else Member.objects.none()
                found = _only(qs, "phone", value) if qs.exists() else None
                found = _AMBIGUOUS if found is None and qs.exists() else found
            if found is None:
                resolved = False
                break
            members.add(found)
        if not resolved:
            continue
        how = f"custom:{template}"
        if _AMBIGUOUS in members or len(members) != 1:
            logger.warning("[Allocation] Custom format %s fits %s but not one clear client — left for reconciliation",
                           template, ref)
            return None, None, how
        return members.pop(), loan, how
    return None, None, None


def _match(reference, msisdn=None):
    """(member, loan or None, how) — see the block comment above."""
    from loans.services.payment_accounts import _gov, custom_templates, enabled_builtins
    from members.models import Member

    gov = _gov()
    on = enabled_builtins(gov)
    ref = _clean(reference)
    if ref:
        if "id_number" in on:
            qs = _members_by_id_number(ref)
            if qs.exists():
                return _only(qs, "id_number", ref), None, "id_number"

            # The ID with a short tag after it — "22835019LN", "24742004l.n", "32869043-":
            # lenders migrating from Loanspur tell clients to pay with ID + "LN".
            tagged = _ID_WITH_TAG.match(ref)
            if tagged:
                qs = _members_by_id_number(tagged.group(1))
                if qs.exists():
                    return _only(qs, "id_number", tagged.group(1)), None, "id_number"

        if "membership_number" in on:
            qs = Member.objects.filter(membership_number__iexact=ref)
            if qs.exists():
                return _only(qs, "membership_number", ref), None, "membership_number"

        if "phone" in on:
            nine = phone_from_reference(ref)
            if nine:
                qs = _members_by_phone_digits(nine)
                if qs.exists():
                    return _only(qs, "phone", ref), None, "phone"

        member, loan, how = _custom_match(ref, custom_templates(gov))
        if how:
            return member, loan, how

    found = members_by_msisdn(msisdn)
    if found:
        how = "msisdn_hash" if msisdn_is_hashed(msisdn) else "msisdn"
        if len(found) > 1:
            logger.warning("[Allocation] Several members match the payer's number — left for reconciliation")
            return None, None, how
        return found[0], None, how
    return None, None, None


def member_for_payment(reference, msisdn=None):
    """
    (member, how) for a payment, or (None, None). `how` says which rule matched,
    for logs and tests. Doesn't look at loans — see open_loan_for_payment().
    """
    member, _loan, how = _match(reference, msisdn)
    return member, how


def open_loan_for_payment(reference, msisdn=None):
    """
    (loan, how) — the open loan a payment goes to, or (None, how/None).
    Rules in the block comment above.
    """
    from loans.services.payment_accounts import enabled_builtins
    if "loan_ref" in enabled_builtins():
        loan = open_loan_by_reference(reference)
        if loan is not None:
            return loan, "loan_ref"
    member, loan, how = _match(reference, msisdn)
    if loan is not None:
        return loan, how
    if member is None:
        return None, how
    return ordered_open_loans(member).first(), how


def spill_over(first_loan, overpayment, *, description, ledger_origin, mpesa_receipt=None,
               payment_date=None, transaction_date=None, transaction_type=None, reference=None,
               c2b_transaction=None, notify=True):
    """
    Apply `overpayment` (what first_loan couldn't take) to the member's other
    open loans, if the organisation has spill-over on.

    Returns (spilled, leftover): spilled went to other loans (each with its own
    ledger entry); leftover is for the caller to credit to the wallet.
    Must run inside the caller's transaction.
    """
    from finance.services.general_ledger_service import GeneralLedgerService
    from loans.models.loan_audit_log import LoanAuditLog
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.services.repayment_schedule_service import LoanScheduleService

    overpayment = Decimal(str(overpayment or 0))
    gov = _governance()
    if overpayment <= ZERO or not (gov and gov.spill_over_repayments):
        return ZERO, overpayment

    remaining, part = overpayment, 1
    for loan in ordered_open_loans(first_loan.applicant, exclude=[first_loan.pk]):
        if remaining <= ZERO:
            break
        # Schedule rows before the loan row — same lock order as the repayment paths.
        list(LoanRepaymentSchedule.objects.select_for_update().filter(loan=loan, is_paid=False))
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in OPEN_STATUSES:
            continue
        left = LoanScheduleService.allocate_payment(loan=loan, amount=remaining, payment_date=payment_date)
        applied = remaining - left
        if applied <= ZERO:
            continue
        part += 1
        GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=applied,
            c2b_transaction=c2b_transaction,
            mpesa_receipt=f"{mpesa_receipt}-{part}" if mpesa_receipt else None,
            description=f"{description} — balance after paying off {first_loan.application_ref}",
            ledger_origin=ledger_origin, transaction_date=transaction_date,
            transaction_type=transaction_type, reference=reference or loan.application_ref,
            notify=notify,
        )
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.REPAYMENT, amount=applied,
            description=(f"{_cur()} {applied} applied from a payment that paid off loan "
                         f"{first_loan.application_ref} (spill-over)."),
            performed_by="system",
            metadata={"spilled_from": first_loan.application_ref, "receipt": mpesa_receipt or ""},
        )
        logger.info("[Allocation] KES %s spilled from %s to %s", applied, first_loan.application_ref,
                    loan.application_ref)
        remaining = left
    return overpayment - remaining, remaining
