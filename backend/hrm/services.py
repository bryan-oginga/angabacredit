"""
Leave rules: counting leave days, balances, and requesting / deciding leave.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from hrm.models import (
    UGANDA_FIXED_HOLIDAYS, UGANDA_LEAVE_TYPES, HRSettings, LeaveAdjustment, LeaveRequest, LeaveType, PublicHoliday,
)

ZERO = Decimal("0")
HALF = Decimal("0.5")


class LeaveError(Exception):
    pass


def _half_days(value: Decimal) -> Decimal:
    """Round to the nearest half day."""
    return (Decimal(value) * 2).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / 2


# ─── Counting days ───────────────────────────────────────────────────────────

def _holidays(start, end) -> set:
    return set(PublicHoliday.objects.filter(date__gte=start, date__lte=end).values_list("date", flat=True))


def working_days(start: date, end: date, *, saturday=None, holidays=None) -> int:
    """Days from start to end (inclusive) that count as leave: weekdays (and Saturdays, if worked), not holidays."""
    if end < start:
        return 0
    if saturday is None:
        saturday = HRSettings.get().saturday_is_workday
    if holidays is None:
        holidays = _holidays(start, end)
    last_workday = 5 if saturday else 4          # Mon=0 … Sat=5
    n, d = 0, start
    while d <= end:
        if d.weekday() <= last_workday and d not in holidays:
            n += 1
        d += timedelta(days=1)
    return n


def leave_days(start, end, half_day=False) -> Decimal:
    if half_day:
        if start != end:
            raise LeaveError("A half day starts and ends on the same day.")
        return HALF if working_days(start, end) else ZERO
    return Decimal(working_days(start, end))


# ─── Balances ────────────────────────────────────────────────────────────────

def entitlement(employee, leave_type: LeaveType, year: int) -> Decimal:
    """This year's days for the type (pro-rated in the year they joined, nothing before)."""
    if leave_type.days_per_year is None:
        return ZERO
    joined = employee.date_joined
    if joined.year > year:
        return ZERO
    days = Decimal(leave_type.days_per_year)
    if leave_type.prorate_first_year and joined.year == year:
        months = 12 - joined.month + 1
        days = _half_days(days * months / 12)
    return days


def _taken(employee, leave_type, year, statuses) -> Decimal:
    """Days of requests in the given statuses that start in `year`."""
    return LeaveRequest.objects.filter(
        employee=employee, leave_type=leave_type, status__in=statuses, start_date__year=year,
    ).aggregate(s=Sum("days"))["s"] or ZERO


def _adjusted(employee, leave_type, year) -> Decimal:
    return LeaveAdjustment.objects.filter(
        employee=employee, leave_type=leave_type, year=year).aggregate(s=Sum("days"))["s"] or ZERO


@dataclass
class Balance:
    leave_type: LeaveType
    year: int
    entitled: Decimal
    carried: Decimal
    adjusted: Decimal
    taken: Decimal
    pending: Decimal

    @property
    def remaining(self):
        return self.entitled + self.carried + self.adjusted - self.taken

    @property
    def available(self):
        return self.remaining - self.pending

    def as_dict(self):
        t = self.leave_type
        return {
            "leave_type": t.pk, "name": t.name, "is_paid": t.is_paid, "has_balance": t.has_balance,
            "year": self.year, "entitled": str(self.entitled), "carried": str(self.carried),
            "adjusted": str(self.adjusted), "taken": str(self.taken), "pending": str(self.pending),
            "remaining": str(self.remaining) if t.has_balance else None,
            "available": str(self.available) if t.has_balance else None,
        }


def balance(employee, leave_type: LeaveType, year: int) -> Balance:
    carried = ZERO
    if leave_type.has_balance and leave_type.max_carry_over > 0:
        # Walk forward from the year they joined: each year's unused days (up to the cap) roll over.
        for y in range(max(employee.date_joined.year, year - 10), year):
            left = (entitlement(employee, leave_type, y) + carried + _adjusted(employee, leave_type, y)
                    - _taken(employee, leave_type, y, ["approved"]))
            carried = max(ZERO, min(left, Decimal(leave_type.max_carry_over)))
    return Balance(
        leave_type=leave_type, year=year,
        entitled=entitlement(employee, leave_type, year), carried=carried,
        adjusted=_adjusted(employee, leave_type, year),
        taken=_taken(employee, leave_type, year, ["approved"]),
        pending=_taken(employee, leave_type, year, ["pending"]),
    )


def balances(employee, year: int) -> list:
    return [balance(employee, t, year).as_dict() for t in LeaveType.objects.filter(is_active=True)]


# ─── Requests ────────────────────────────────────────────────────────────────

def _check(employee, leave_type, start, end, days):
    if end < start:
        raise LeaveError("The leave ends before it starts.")
    if start.year != end.year:
        raise LeaveError("Leave can't run into the next year. Split it into two requests.")
    if not leave_type.is_active:
        raise LeaveError(f"{leave_type.name} is switched off.")
    if employee.status != "active":
        raise LeaveError(f"{employee.full_name} has left.")
    if start < employee.date_joined:
        raise LeaveError(f"{employee.full_name} joined on {employee.date_joined:%d %b %Y}.")
    if days <= 0:
        raise LeaveError("Those dates are all weekends or public holidays: there are no leave days in them.")
    clash = (LeaveRequest.objects.filter(employee=employee, status__in=LeaveRequest.LIVE)
             .filter(start_date__lte=end, end_date__gte=start))
    if (c := clash.first()) is not None:
        raise LeaveError(f"This overlaps {c.leave_type.name.lower()} from {c.start_date:%d %b} to {c.end_date:%d %b}.")
    if leave_type.has_balance:
        available = balance(employee, leave_type, start.year).available
        if days > available:
            raise LeaveError(f"{employee.first_name} has {available} {leave_type.name.lower()} day(s) left "
                             f"for {start.year}; this asks for {days}.")


@transaction.atomic
def request_leave(employee, leave_type, start, end, *, half_day=False, reason="", handover_note="", by=None,
                  approve=False):
    """Create a request. `approve`: an approver entering leave already agreed (skips the waiting step)."""
    days = leave_days(start, end, half_day)
    _check(employee, leave_type, start, end, days)
    req = LeaveRequest.objects.create(
        employee=employee, leave_type=leave_type, start_date=start, end_date=end, half_day=half_day, days=days,
        reason=reason, handover_note=handover_note, requested_by=by,
    )
    if approve:
        decide(req, approve=True, by=by, note="Entered as approved")
    return req


@transaction.atomic
def decide(req: LeaveRequest, *, approve: bool, by=None, note=""):
    req = LeaveRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != LeaveRequest.Status.PENDING:
        raise LeaveError("This request has already been decided.")
    if approve and req.leave_type.has_balance:
        b = balance(req.employee, req.leave_type, req.start_date.year)
        # `remaining` counts approved leave only, so other pending requests don't block this one.
        if req.days > b.remaining:
            raise LeaveError(f"Not enough {req.leave_type.name.lower()} left: {b.remaining} day(s), "
                             f"this request is {req.days}.")
    req.status = LeaveRequest.Status.APPROVED if approve else LeaveRequest.Status.REJECTED
    req.decided_by, req.decided_at, req.decision_note = by, timezone.now(), (note or "")[:255]
    req.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    return req


@transaction.atomic
def cancel(req: LeaveRequest, *, by=None, today=None, note=""):
    req = LeaveRequest.objects.select_for_update().get(pk=req.pk)
    today = today or timezone.localdate()
    if req.status not in LeaveRequest.LIVE:
        raise LeaveError("Only pending or approved leave can be cancelled.")
    if req.status == LeaveRequest.Status.APPROVED and req.start_date <= today:
        raise LeaveError("This leave has already started. Ask HR to adjust the balance instead.")
    req.status = LeaveRequest.Status.CANCELLED
    req.decided_by, req.decided_at = by, timezone.now()
    req.decision_note = (note or req.decision_note or "")[:255]
    req.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    return req


def on_leave(day: date):
    """Approved leave covering `day`."""
    return (LeaveRequest.objects.filter(status="approved", start_date__lte=day, end_date__gte=day)
            .select_related("employee", "leave_type"))


# ─── Payroll ─────────────────────────────────────────────────────────────────

def unpaid_leave_days(employee, first: date, last: date) -> Decimal:
    """Approved unpaid leave days that fall between first and last (inclusive): payroll cuts basic pay by these."""
    rows = LeaveRequest.objects.filter(
        employee=employee, status="approved", leave_type__is_paid=False, start_date__lte=last, end_date__gte=first,
    )
    total = ZERO
    if not rows:
        return total
    saturday = HRSettings.get().saturday_is_workday
    holidays = _holidays(first, last)
    for r in rows:
        if r.half_day:
            total += r.days
        else:
            total += working_days(max(r.start_date, first), min(r.end_date, last), saturday=saturday, holidays=holidays)
    return total


# ─── Starting data ───────────────────────────────────────────────────────────

def load_default_leave_types() -> int:
    n = 0
    for i, row in enumerate(UGANDA_LEAVE_TYPES):
        _, made = LeaveType.objects.get_or_create(name=row["name"], defaults={**row, "position": i})
        n += made
    return n


def load_fixed_holidays(year: int) -> int:
    n = 0
    for month, day, name in UGANDA_FIXED_HOLIDAYS:
        _, made = PublicHoliday.objects.get_or_create(date=date(year, month, day), defaults={"name": name})
        n += made
    return n


def expiring_documents(today=None, within_days=30):
    from hrm.models import EmployeeDocument
    today = today or timezone.localdate()
    return (EmployeeDocument.objects.filter(expires_on__isnull=False, expires_on__lte=today + timedelta(days=within_days),
                                            employee__status="active")
            .select_related("employee").order_by("expires_on"))
