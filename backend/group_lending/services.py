"""
Group lending rules and money movements.

  loan_errors(member, principal)   checks a new loan against the group rules
  on_loan_created(loan)            links the loan to the group, adds the group as guarantors
  deposit / refund / apply_to_loan savings movements (posted to the books when accounting is on)
  collection_sheet / record_collection   one meeting's repayments and savings in one go
"""
import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from group_lending.models import (
    GroupLendingSettings, GroupLoan, GroupMembership, GroupSavingsTransaction, LendingGroup,
)
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("group_lending")

ZERO = Decimal("0.00")
Kind = GroupSavingsTransaction.Kind


class GroupLendingError(Exception):
    pass


def plan_allows() -> bool:
    from settings.models.tenant_features import TenantFeatures
    return TenantFeatures.for_tenant().is_enabled("group_lending")


def org_enabled() -> bool:
    """The organisation's switch. Read without creating the settings row."""
    return bool(GroupLendingSettings.objects.filter(pk=1).values_list("enabled", flat=True).first())


def feature_on() -> bool:
    """Group lending is in use: the plan includes it and the organisation has switched it on."""
    return plan_allows() and org_enabled()


def money(value) -> str:
    return f"{_cur()} {Decimal(value):,.0f}"


# ── Lookups ───────────────────────────────────────────────────────────────────

def active_membership(member):
    return (GroupMembership.objects.filter(member=member, is_active=True)
            .select_related("group").first())


def savings_balance(member) -> Decimal:
    totals = dict(
        GroupSavingsTransaction.objects.filter(member=member).values_list("kind").annotate(total=Sum("amount"))
    )
    return (totals.get(Kind.DEPOSIT) or ZERO) - (totals.get(Kind.WITHDRAWAL) or ZERO) - (totals.get(Kind.APPLIED) or ZERO)


def savings_balances(member_ids) -> dict:
    """{member_id: balance} for many members in one query."""
    out = {}
    rows = (GroupSavingsTransaction.objects.filter(member_id__in=member_ids)
            .values("member_id", "kind").annotate(total=Sum("amount")))
    for r in rows:
        sign = 1 if r["kind"] == Kind.DEPOSIT else -1
        out[r["member_id"]] = out.get(r["member_id"], ZERO) + sign * r["total"]
    return out


def _open_loans(member_ids):
    from loans.models.loan_application import LoanApplication
    return LoanApplication.objects.filter(applicant_id__in=member_ids,
                                          loan_status__in=LoanApplication.ACTIVE_STATUSES)


def _repayable_loans(member_ids):
    from loans.models.loan_application import LoanApplication
    return LoanApplication.objects.filter(
        applicant_id__in=member_ids,
        loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
    )


def amounts_due(member_ids, on_date, overdue_only=False) -> dict:
    """{member_id: unpaid amount on installments due by on_date (before it, if overdue_only)}."""
    from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    date_q = Q(due_date__lt=on_date) if overdue_only else Q(due_date__lte=on_date)
    rows = (
        LoanRepaymentSchedule.objects
        .filter(date_q, loan__applicant_id__in=member_ids, is_paid=False,
                loan__loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE])
        .annotate(remaining=BALANCE_REMAINING_EXPR)
        .values("loan__applicant_id").annotate(total=Sum("remaining"))
    )
    return {r["loan__applicant_id"]: r["total"] or ZERO for r in rows if (r["total"] or ZERO) > 0}


def active_member_ids(group):
    return list(group.memberships.filter(is_active=True).values_list("member_id", flat=True))


# ── Loan rules ────────────────────────────────────────────────────────────────

def loan_errors(member, principal) -> dict:
    """Field errors for a new loan to `member`, or {} when the group rules allow it (or don't apply)."""
    if not feature_on():
        return {}
    membership = active_membership(member)
    if membership is None:
        return {}
    group, rules = membership.group, GroupLendingSettings.get()
    if group.status != LendingGroup.Status.ACTIVE:
        return {"applicant": f"{group.name} is inactive. Reactivate the group before lending to its members."}

    size = group.memberships.filter(is_active=True).count()
    if size < rules.min_group_size:
        return {"applicant": f"{group.name} has {size} active members; groups need at least "
                             f"{rules.min_group_size} before members can borrow."}

    if rules.block_when_group_in_arrears:
        behind = amounts_due(active_member_ids(group), timezone.localdate(), overdue_only=True)
        if behind:
            from members.models import Member
            names = ", ".join(m.full_name for m in Member.objects.filter(pk__in=list(behind)[:3]))
            return {"applicant": f"{group.name} is in arrears ({money(sum(behind.values()))} overdue: {names}). "
                                 "Clear the arrears before new loans in this group."}

    if rules.savings_multiplier > 0:
        saved = savings_balance(member)
        limit = (saved * rules.savings_multiplier).quantize(Decimal("1"))
        if principal > limit:
            return {"principal_amount": (
                f"{member.full_name} has {money(saved)} in savings, which allows up to {money(limit)} "
                f"({rules.savings_multiplier.normalize()}× savings).")}
    return {}


def eligibility(member) -> dict:
    """What the loan form shows for a client in a group."""
    membership = active_membership(member) if feature_on() else None
    if membership is None:
        return {"in_group": False}
    rules = GroupLendingSettings.get()
    saved = savings_balance(member)
    errors = loan_errors(member, Decimal("1"))
    return {
        "in_group": True,
        "group": {"id": membership.group_id, "name": membership.group.name},
        "savings": str(saved),
        "multiplier": str(rules.savings_multiplier.normalize()),
        "max_loan": str((saved * rules.savings_multiplier).quantize(Decimal("1"))) if rules.savings_multiplier > 0 else None,
        "blocked": errors.get("applicant"),
        "group_guarantees": rules.group_guarantees,
    }


def on_loan_created(loan):
    """Link a new loan to the borrower's group and add the other members as guarantors."""
    if not feature_on():
        return
    membership = active_membership(loan.applicant)
    if membership is None:
        return
    GroupLoan.objects.get_or_create(loan=loan, defaults={"group": membership.group})
    if not GroupLendingSettings.get().group_guarantees:
        return
    from loans.models.loan_gaurantor import LoanGuarantor
    others = (membership.group.memberships.filter(is_active=True).exclude(member=loan.applicant)
              .select_related("member__tenant_user"))
    LoanGuarantor.objects.bulk_create([
        LoanGuarantor(
            loan_application=loan, member=m.member, full_name=m.member.full_name[:100],
            phone_number=(m.member.phone_number or "")[:15],
            business_name=f"Group guarantee: {membership.group.name}"[:200],
        )
        for m in others
    ])


# ── Savings ───────────────────────────────────────────────────────────────────

def _positive(amount):
    amount = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    if amount <= 0:
        raise GroupLendingError("Enter an amount greater than zero.")
    return amount


def _post_to_books(txn):
    from finance.services import accounting_service as acc
    if txn.kind != Kind.APPLIED and acc.is_enabled():
        acc._guarded("group_savings", txn.pk, acc.post_group_savings, txn)


def deposit(member, amount, *, method="cash", reference="", date=None, notes="", recorded_by=""):
    amount = _positive(amount)
    membership = active_membership(member)
    with transaction.atomic():
        txn = GroupSavingsTransaction.objects.create(
            member=member, group=membership.group if membership else None, kind=Kind.DEPOSIT, amount=amount,
            method=method or "cash", reference=reference, date=date or timezone.localdate(), notes=notes,
            recorded_by=recorded_by,
        )
        _post_to_books(txn)
    return txn


def refund(member, amount, *, method="cash", reference="", date=None, notes="", recorded_by=""):
    """Pay savings back. Only once the member has no open loan: the savings secure it."""
    amount = _positive(amount)
    with transaction.atomic():
        balance = savings_balance(member)
        if _open_loans([member.pk]).exists():
            raise GroupLendingError(f"{member.full_name} has an open loan. Savings are security and can only "
                                    "be refunded once every loan is closed.")
        if amount > balance:
            raise GroupLendingError(f"{member.full_name} has only {money(balance)} in savings.")
        membership = active_membership(member)
        txn = GroupSavingsTransaction.objects.create(
            member=member, group=membership.group if membership else None, kind=Kind.WITHDRAWAL, amount=amount,
            method=method or "cash", reference=reference, date=date or timezone.localdate(), notes=notes,
            recorded_by=recorded_by,
        )
        _post_to_books(txn)
    return txn


def apply_to_loan(member, loan, amount, *, notes="", recorded_by=""):
    """Use a member's savings to pay their loan (e.g. clearing arrears)."""
    from finance.services import accounting_service as acc
    from loans.services.manual_repayment_service import record_manual_repayment

    amount = _positive(amount)
    if loan.applicant_id != member.pk:
        raise GroupLendingError("Savings can only be applied to the member's own loan.")
    with transaction.atomic():
        balance = savings_balance(member)
        if amount > balance:
            raise GroupLendingError(f"{member.full_name} has only {money(balance)} in savings.")
        if amount > loan.outstanding_balance:
            raise GroupLendingError(f"{loan.application_ref} only owes {money(loan.outstanding_balance)}.")
        membership = active_membership(member)
        txn = GroupSavingsTransaction.objects.create(
            member=member, group=membership.group if membership else None, kind=Kind.APPLIED, amount=amount,
            loan=loan, date=timezone.localdate(), notes=notes, recorded_by=recorded_by,
        )
        if acc.is_enabled():
            acc.ensure_account(acc.GROUP_SAVINGS)
        # "via SAVINGS" books the repayment against the savings liability, not cash.
        record_manual_repayment(
            loan=loan, amount=amount, payment_date=txn.date, payment_method="savings",
            reference=f"SAV-{txn.pk}", notes="Paid from group savings", performed_by=recorded_by,
        )
    return txn


# ── Membership ────────────────────────────────────────────────────────────────

def add_member(group, member, role=GroupMembership.Role.MEMBER):
    current = active_membership(member)
    if current is not None:
        raise GroupLendingError(f"{member.full_name} is already in {current.group.name}.")
    if not member.is_activated:
        raise GroupLendingError(f"{member.full_name} isn't activated yet.")
    return GroupMembership.objects.create(group=group, member=member, role=role)


def remove_member(membership):
    if _open_loans([membership.member_id]).exists():
        raise GroupLendingError(f"{membership.member.full_name} has an open loan the group guarantees. "
                                "They can leave once it is closed.")
    membership.is_active = False
    membership.left_on = timezone.localdate()
    membership.save(update_fields=["is_active", "left_on"])


# ── Summaries ─────────────────────────────────────────────────────────────────

def _outstanding(member_ids) -> dict:
    rows = (_repayable_loans(member_ids).values("applicant_id")
            .annotate(total=Sum("outstanding_balance")))
    return {r["applicant_id"]: r["total"] or ZERO for r in rows}


def member_rows(group, on_date=None):
    """One row per active member: role, savings, open loan, outstanding, overdue, due by on_date."""
    on_date = on_date or timezone.localdate()
    memberships = list(group.memberships.filter(is_active=True).select_related("member__tenant_user"))
    ids = [m.member_id for m in memberships]
    saved = savings_balances(ids)
    outstanding = _outstanding(ids)
    overdue = amounts_due(ids, timezone.localdate(), overdue_only=True)
    due = amounts_due(ids, on_date)
    loans = {}
    for loan in _open_loans(ids).order_by("application_date", "id"):
        loans.setdefault(loan.applicant_id, loan)
    rows = []
    for m in memberships:
        loan = loans.get(m.member_id)
        rows.append({
            "membership_id": m.pk, "member_id": m.member_id, "name": m.member.full_name,
            "phone": m.member.phone_number, "membership_number": m.member.membership_number,
            "role": m.role, "joined_on": m.joined_on,
            "savings": str(saved.get(m.member_id, ZERO)),
            "loan": {"id": loan.pk, "ref": loan.application_ref, "status": loan.loan_status} if loan else None,
            "outstanding": str(outstanding.get(m.member_id, ZERO)),
            "overdue": str(overdue.get(m.member_id, ZERO)),
            "due": str(due.get(m.member_id, ZERO)),
        })
    return rows


def totals(rows) -> dict:
    s = lambda key: str(sum((Decimal(r[key]) for r in rows), ZERO))
    return {"members": len(rows), "savings": s("savings"), "outstanding": s("outstanding"),
            "overdue": s("overdue"), "due": s("due"),
            "members_behind": sum(1 for r in rows if Decimal(r["overdue"]) > 0)}


# ── Meeting collection ────────────────────────────────────────────────────────

def record_collection(group, rows, *, date, method="cash", reference="", recorded_by=""):
    """
    One meeting: rows of {member_id, repayment, savings}. Repayments go to the
    member's oldest repayable loan (spill-over rules apply as for any manual
    repayment). All or nothing: an error on any row records nothing.
    """
    from loans.services.manual_repayment_service import RepaymentNotAllowed, record_manual_repayment

    member_ids = set(active_member_ids(group))
    done = {"repayments": ZERO, "savings": ZERO, "count": 0}
    ref = reference or f"{group.name[:40]} meeting {date:%d %b %Y}"
    with transaction.atomic():
        for i, row in enumerate(rows):
            member_id = int(row.get("member_id") or 0)
            if member_id not in member_ids:
                raise GroupLendingError(f"Row {i + 1}: not an active member of {group.name}.")
            repayment = Decimal(str(row.get("repayment") or 0))
            saving = Decimal(str(row.get("savings") or 0))
            if repayment < 0 or saving < 0:
                raise GroupLendingError(f"Row {i + 1}: amounts can't be negative.")
            if repayment > 0:
                loan = _repayable_loans([member_id]).order_by("disbursement_date", "id").first()
                if loan is None:
                    raise GroupLendingError(f"Row {i + 1}: this member has no running loan to repay.")
                try:
                    record_manual_repayment(
                        loan=loan, amount=repayment, payment_date=date, payment_method=method,
                        reference=ref, notes=f"{group.name} meeting", performed_by=recorded_by,
                    )
                except RepaymentNotAllowed as exc:
                    raise GroupLendingError(f"Row {i + 1}: {exc}")
                done["repayments"] += repayment
            if saving > 0:
                from members.models import Member
                deposit(Member.objects.get(pk=member_id), saving, method=method, reference=ref, date=date,
                        notes=f"{group.name} meeting", recorded_by=recorded_by)
                done["savings"] += saving
            if repayment > 0 or saving > 0:
                done["count"] += 1
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in done.items()}
