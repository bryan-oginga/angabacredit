"""
Shared math behind staff collection performance/targets — used by both the
business_admin-facing StaffPerformanceView (staff/api/views/staff_performance.py)
and the staff-facing MyPerformanceView (staff/api/views/my_performance.py) so
the two can never show different numbers for the same officer/month.

Target model:
  - MonthlyCollectionTarget — one org-wide amount per calendar month.
  - OfficerTarget — an officer's own target, set by an admin, effective from
    its month until replaced (so it carries forward).
An officer with a personal collection target is measured against it. Every
other active officer gets an equal share of what the org target leaves after
the personal targets: max(org − sum(personal), 0) ÷ officers without one —
computed fresh on every read, so it always reflects today's headcount. With
no personal targets this is the plain even split it has always been.

Any staff member can be given a target, and a loan can be assigned to any
staff member. Whose loans count as theirs (staff_loans_q): each loan has one
owner — the staff member it's assigned to; if unassigned, the client's
account manager; failing that, whoever registered the client. A loan
officer's are only the loans assigned to them. The org-target split stays
among loan officers — other staff only have a target an admin sets, and
their collections overlap the officers', so they never eat into the split.

Target method (staff.models.TargetSettings): the above is FIXED. Under
PORTFOLIO nobody types an amount — each officer's target is what falls due
that month on their own loans (get_expected: instalments incl. interest and
fees, plus penalties), and the org target is the officers' total.

Offsets: an instalment closed by a rollover (the balance moved onto a new
loan) only counts for what was actually paid on it — the rest is now due on
the new loan, so counting both would double the officer's dues. The rollover
itself posts no repayment, so it never counts as collected either.

Collections are the main measure (score = collected ÷ target). New clients —
borrowers whose first-ever loan was released in the month — are tracked
against an optional personal target beside it.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import TruncDate


def _d(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal("0.00")


def month_bounds(month_date: date) -> tuple[date, date]:
    start = month_date.replace(day=1)
    last_day = monthrange(start.year, start.month)[1]
    end = start.replace(day=last_day)
    return start, end


def get_active_loan_officer_count() -> int:
    from tenant_accounts.models.tenant_user import TenantUser
    return TenantUser.objects.filter(role="loan_officer", is_active=True).count()


def get_target_method() -> str:
    from staff.models.target_settings import TargetSettings
    return TargetSettings.current_method()


def is_portfolio() -> bool:
    from staff.models.target_settings import TargetSettings
    return get_target_method() == TargetSettings.Method.PORTFOLIO


def get_org_target_for_month(month_date: date) -> Decimal:
    """The org target: the stored amount, or under PORTFOLIO the officers' dues combined."""
    if is_portfolio():
        return get_target_plan(month_date)["org_target"]
    return _fixed_org_target(month_date)


def _fixed_org_target(month_date: date) -> Decimal:
    from staff.models.collection_target import MonthlyCollectionTarget
    target = MonthlyCollectionTarget.objects.filter(month=month_date.replace(day=1)).first()
    return _d(target.target_amount) if target else Decimal("0.00")


def effective_officer_targets(month_date: date, officer_ids=None) -> dict:
    """{officer id: OfficerTarget in force for the month} — the latest row on or before it."""
    from staff.models.officer_target import OfficerTarget
    qs = OfficerTarget.objects.filter(month__lte=month_date.replace(day=1))
    if officer_ids is not None:
        qs = qs.filter(officer_id__in=list(officer_ids))
    out = {}
    for row in qs.order_by("officer_id", "-month"):
        out.setdefault(row.officer_id, row)
    return out


def staff_loans_q(tenant_user, prefix=""):
    """
    Q selecting the loans credited to this staff member (prefix = path to LoanApplication).
    One owner per loan, so nothing is counted for two people: the assignee; on an
    unassigned loan the client's account manager, else whoever registered the client.
    """
    from django.db.models import Q
    q = Q(**{f"{prefix}assigned_officer": tenant_user})
    if tenant_user.role != "loan_officer":
        unassigned = Q(**{f"{prefix}assigned_officer__isnull": True})
        q |= unassigned & Q(**{f"{prefix}applicant__account_manager": tenant_user})
        q |= unassigned & Q(**{f"{prefix}applicant__account_manager__isnull": True}) \
            & Q(**{f"{prefix}applicant__registered_by": tenant_user})
    return q


def owned_loans_q(prefix=""):
    """Q selecting loans credited to some staff member (the union of every staff_loans_q)."""
    from django.db.models import Q
    return (Q(**{f"{prefix}assigned_officer__isnull": False})
            | Q(**{f"{prefix}applicant__account_manager__isnull": False})
            | Q(**{f"{prefix}applicant__registered_by__isnull": False}))


def get_expected(tenant_user, start: date, end: date) -> dict:
    """What fell due on this staffer's loans in [start, end] (instalments + penalties), and how much is paid."""
    from django.db.models import Case, Count, Exists, F, OuterRef, Sum, When
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    S = LoanApplication.LoanStatus
    # Offset: an instalment the rollover closed counts only for what was paid on it.
    rolled_over = Exists(LoanApplication.objects.filter(rolled_over_from_id=OuterRef("loan_id")))
    agg = LoanRepaymentSchedule.objects.filter(
        staff_loans_q(tenant_user, "loan__"), due_date__gte=start, due_date__lte=end,
        loan__loan_status__in=[S.ACTIVE, S.DISBURSED, S.CLOSED, S.WRITTEN_OFF],
    ).annotate(offset=rolled_over).aggregate(
        due=Sum(Case(When(offset=True, is_paid=True, then=F("amount_paid")),
                     default=F("amount_due") + F("penalty_amount"))),
        paid=Sum("amount_paid"), loans=Count("loan_id", distinct=True))
    due, paid = _d(agg["due"]), _d(agg["paid"])
    paid = min(paid, due) if due > 0 else paid
    return {
        "expected": due, "expected_paid": paid, "expected_balance": max(due - paid, Decimal("0.00")),
        "expected_loans": agg["loans"] or 0,
        "expected_rate": (paid / due * 100).quantize(Decimal("0.01")) if due > 0 else Decimal("0.00"),
    }


def get_target_plan(month_date: date) -> dict:
    """
    Every active loan officer's collection target for the month and where it
    comes from — plus any other active staff member an admin gave a target:
    {"targets": {user id: (amount, "personal" | "split")},
    "split_amount", "personal_total", "org_target", "over_allocated"}.
    personal_total counts loan officers only (it's what the split is taken from).
    """
    from tenant_accounts.models.tenant_user import TenantUser
    officer_ids = list(TenantUser.objects.filter(role="loan_officer", is_active=True).values_list("id", flat=True))
    if is_portfolio():
        return _portfolio_plan(month_date, officer_ids)
    rows = effective_officer_targets(month_date, officer_ids)
    personal = {oid: _d(r.collection_target) for oid, r in rows.items() if r.collection_target is not None}
    org_target = _fixed_org_target(month_date)
    personal_total = sum(personal.values(), Decimal("0.00"))
    others = [oid for oid in officer_ids if oid not in personal]
    left = max(org_target - personal_total, Decimal("0.00"))
    split = (left / len(others)).quantize(Decimal("0.01")) if others and left > 0 else Decimal("0.00")
    targets = {oid: (amount, "personal") for oid, amount in personal.items()}
    targets.update({oid: (split, "split") for oid in others})
    # Other staff with a target of their own (not part of the split).
    for uid, row in effective_officer_targets(month_date).items():
        if uid not in targets and row.collection_target is not None and uid in _active_staff_ids():
            targets[uid] = (_d(row.collection_target), "personal")
    return {
        "targets": targets, "split_amount": split, "personal_total": personal_total,
        "org_target": org_target, "over_allocated": org_target > 0 and personal_total > org_target,
    }


def _portfolio_plan(month_date: date, officer_ids: list) -> dict:
    """
    PORTFOLIO: every target is what falls due in the month on that person's own
    loans. Covers every loan officer, plus any other staff member with loans due
    (loans can be assigned to anyone). staff_loans_q gives each loan one owner,
    so the org target — everyone's dues added up — counts each loan once.
    """
    from tenant_accounts.models.tenant_user import TenantUser
    start, end = month_bounds(month_date)
    targets = {}
    for u in TenantUser.objects.filter(is_active=True).exclude(role="member"):
        due = get_expected(u, start, end)["expected"]
        if due > 0 or u.id in officer_ids:
            targets[u.id] = (due, "portfolio")
    org_target = sum((t[0] for t in targets.values()), Decimal("0.00"))
    return {
        "targets": targets, "split_amount": Decimal("0.00"), "personal_total": Decimal("0.00"),
        "org_target": org_target, "over_allocated": False,
    }


def _active_staff_ids() -> set:
    from tenant_accounts.models.tenant_user import TenantUser
    return set(TenantUser.objects.filter(is_active=True).exclude(role="member").values_list("id", flat=True))


def get_individual_target(month_date: date, tenant_user=None) -> Decimal:
    """An officer's collection target; without one, the share an officer with no personal target gets."""
    plan = get_target_plan(month_date)
    if tenant_user is not None and tenant_user.id in plan["targets"]:
        return plan["targets"][tenant_user.id][0]
    if tenant_user is not None and is_portfolio():
        return get_expected(tenant_user, *month_bounds(month_date))["expected"]
    if tenant_user is not None:
        # Not in the plan (deactivated) — their own target, if any.
        row = effective_officer_targets(month_date, [tenant_user.id]).get(tenant_user.id)
        if row and row.collection_target is not None:
            return _d(row.collection_target)
        if tenant_user.role != "loan_officer":
            return Decimal("0.00")   # only loan officers share the org target
    return plan["split_amount"]


def get_new_clients(month_date: date, users) -> dict:
    """{user id: borrowers whose first-ever released loan — one of this staffer's loans — went out in the month}."""
    from django.db.models import Exists, OuterRef
    from loans.models.loan_application import LoanApplication
    S = LoanApplication.LoanStatus
    released = [S.ACTIVE, S.DISBURSED, S.CLOSED, S.WRITTEN_OFF]
    start, end = month_bounds(month_date)
    earlier = LoanApplication.objects.filter(
        applicant_id=OuterRef("applicant_id"), loan_status__in=released,
        disbursement_date__lt=OuterRef("disbursement_date"),
    )
    first_loans = LoanApplication.objects.filter(
        loan_status__in=released, disbursement_date__date__gte=start, disbursement_date__date__lte=end,
    ).annotate(repeat=Exists(earlier)).filter(repeat=False)
    return {u.id: first_loans.filter(staff_loans_q(u)).values("applicant_id").distinct().count() for u in users}


def get_collected_amount(tenant_user, month_date: date) -> Decimal:
    from finance.models.general_ledger import GeneralLedger
    start, end = month_bounds(month_date)
    total = GeneralLedger.objects.filter(
        staff_loans_q(tenant_user, "loan_application__"),
        transaction_type__in=[
            GeneralLedger.TransactionType.REPAYMENT,
            GeneralLedger.TransactionType.MANUAL_REPAYMENT,
        ],
        entry_type=GeneralLedger.EntryType.CREDIT,
        transaction_date__date__gte=start,
        transaction_date__date__lte=end,
    ).aggregate(total=Sum("amount"))["total"]
    return _d(total)


def week_buckets(month_date: date) -> list[dict]:
    """Always exactly 4 calendar buckets spanning the whole month, splitting
    days as evenly as possible — not ISO weeks (which can span two months
    and would make an intra-month trend confusing), and not rigid 7-day
    chunks either (that spawns a tiny trailing "Week 5" for any month
    longer than 28 days). Shared by the admin report and the officer's own
    page so both split a month the same way."""
    start, end = month_bounds(month_date)
    base, extra = divmod(end.day, 4)
    buckets = []
    day = 1
    for week_no in range(1, 5):
        length = base + (1 if week_no <= extra else 0)
        bucket_end_day = day + length - 1
        buckets.append({
            "label": f"Week {week_no}",
            "start_date": start.replace(day=day),
            "end_date": start.replace(day=bucket_end_day),
        })
        day = bucket_end_day + 1
    return buckets


def weekly_from_daily(daily: list[dict], month_date: date) -> list[dict]:
    """Roll get_daily_collections() rows up into the 4 week_buckets()."""
    out = []
    for b in week_buckets(month_date):
        s, e = b["start_date"].isoformat(), b["end_date"].isoformat()
        total = sum((_d(r["amount"]) for r in daily if s <= r["date"] <= e), Decimal("0.00"))
        out.append({"label": b["label"], "start_date": s, "end_date": e, "collected_amount": total})
    return out


def get_daily_collections(tenant_user, month_date: date) -> list[dict]:
    """Day-by-day collected amounts for the month — powers the staff's own
    'daily report' / follow-up view."""
    from finance.models.general_ledger import GeneralLedger
    start, end = month_bounds(month_date)
    rows = (
        GeneralLedger.objects.filter(
            staff_loans_q(tenant_user, "loan_application__"),
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            entry_type=GeneralLedger.EntryType.CREDIT,
            transaction_date__date__gte=start,
            transaction_date__date__lte=end,
        )
        .annotate(day=TruncDate("transaction_date"))
        .values("day")
        .annotate(total=Sum("amount"))
        .order_by("day")
    )
    return [{"date": r["day"].isoformat(), "amount": _d(r["total"])} for r in rows]


def build_performance_summary(tenant_user, month_date: date) -> dict:
    """
    Core numbers for one loan officer, one month. Both StaffPerformanceView
    (admin viewing a staff member) and MyPerformanceView (staff viewing
    themselves) call this so the figures are always identical for the same
    officer/month regardless of who's asking.
    """
    plan = get_target_plan(month_date)
    target, source = plan["targets"].get(tenant_user.id, (None, "split" if tenant_user.role == "loan_officer" else "none"))
    if target is None:
        target = get_individual_target(month_date, tenant_user)
    own = effective_officer_targets(month_date, [tenant_user.id]).get(tenant_user.id)
    collected = get_collected_amount(tenant_user, month_date)
    pending = max(target - collected, Decimal("0.00"))
    collection_rate = (
        (collected / target * 100).quantize(Decimal("0.01"))
        if target > 0 else Decimal("0.00")
    )
    return {
        "month": month_date.strftime("%Y-%m"),
        "org_target_amount": get_org_target_for_month(month_date),
        "active_loan_officer_count": get_active_loan_officer_count(),
        "target_amount": target,
        "target_source": source,
        "split_amount": plan["split_amount"],
        "personal_total": plan["personal_total"],
        "collected_amount": collected,
        "new_clients": get_new_clients(month_date, [tenant_user])[tenant_user.id],
        "new_clients_target": own.new_clients_target if own else None,
        "pending_amount": pending,
        "collection_rate": collection_rate,
        # What fell due on their loans this month and how much of it is paid.
        **get_expected(tenant_user, *month_bounds(month_date)),
        # Deliberately the same number as collection_rate — see the design
        # decision this was built against: a staff "score" that's anything
        # other than the plain collection rate needs a formula staff can be
        # held accountable to, which wasn't asked for here.
        "staff_score": collection_rate,
    }


def _step_back_one_month(month_date: date) -> date:
    return (month_date.replace(day=1) - timedelta(days=1)).replace(day=1)


def get_org_collected_amount(month_date: date) -> Decimal:
    """Org-wide collected amount for the month — on every loan credited to a staff member."""
    from finance.models.general_ledger import GeneralLedger
    start, end = month_bounds(month_date)
    total = GeneralLedger.objects.filter(
        owned_loans_q("loan_application__"),
        transaction_type__in=[
            GeneralLedger.TransactionType.REPAYMENT,
            GeneralLedger.TransactionType.MANUAL_REPAYMENT,
        ],
        entry_type=GeneralLedger.EntryType.CREDIT,
        transaction_date__date__gte=start,
        transaction_date__date__lte=end,
    ).aggregate(total=Sum("amount"))["total"]
    return _d(total)


def get_org_monthly_trend(months: int = 6, end_month: date | None = None) -> list[dict]:
    """
    Org-wide target vs collected for each of the last `months` calendar
    months, oldest first, ending at `end_month` (defaults to the real
    current month — deliberately NOT tied to whatever month a page is
    currently browsing, so the trend stays a stable reference view).
    Uses the actual historical MonthlyCollectionTarget row for each past
    month (a real stored value, unlike the live-computed individual split),
    so this never redraws itself differently on a later read.
    """
    cursor = (end_month or date.today()).replace(day=1)
    rows = []
    for _ in range(months):
        target = get_org_target_for_month(cursor)
        collected = get_org_collected_amount(cursor)
        rate = (
            (collected / target * 100).quantize(Decimal("0.01"))
            if target > 0 else Decimal("0.00")
        )
        rows.append({
            "month": cursor.strftime("%Y-%m"),
            "target_amount": target,
            "collected_amount": collected,
            "collection_rate": rate,
        })
        cursor = _step_back_one_month(cursor)
    return list(reversed(rows))


def get_officer_monthly_trend(tenant_user, months: int = 6, end_month: date | None = None) -> list[dict]:
    """Same idea as get_org_monthly_trend but for one officer — reuses
    build_performance_summary so it can never disagree with the single-month
    views."""
    cursor = (end_month or date.today()).replace(day=1)
    rows = []
    for _ in range(months):
        rows.append(build_performance_summary(tenant_user, cursor))
        cursor = _step_back_one_month(cursor)
    return list(reversed(rows))


def parse_month_param(raw: str | None, default: date) -> date:
    """Parses a "YYYY-MM" query param into a date (1st of that month);
    falls back to `default` (the tenant's current local month) if absent
    or malformed."""
    if not raw:
        return default.replace(day=1)
    try:
        year, month = raw.split("-")
        return date(int(year), int(month), 1)
    except (ValueError, TypeError):
        return default.replace(day=1)
