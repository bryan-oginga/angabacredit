"""
Loan-limit review from a member's own repayment history in LendPoint.

The statement analysis (insights) sets a starting limit; after that the best
evidence is how the member repaid *this* lender. Like Fuliza/Tala, limits step
up after on-time repayment and step down or hold after arrears. The review only
suggests — staff apply it from the member page.
"""
import math
from dataclasses import dataclass, asdict
from datetime import date
from decimal import Decimal
from typing import Optional

from django.db.models import Max, Sum

# Paid within this many days of the due date still counts as on time.
GRACE_DAYS = 3
STEP_UP = 1.5


@dataclass
class TrackRecord:
    loans_repaid: int = 0
    loans_active: int = 0
    loans_written_off: int = 0
    loans_rolled_over: int = 0
    installments_due: int = 0
    installments_on_time: int = 0
    max_days_late: int = 0
    days_overdue_now: int = 0
    penalties_charged: float = 0.0
    largest_repaid: float = 0.0


def _floor_500(amount: float) -> float:
    return float(math.floor(amount / 500) * 500)


def decide(record: TrackRecord, current_limit: float, product_cap: Optional[float]) -> dict:
    """
    Pure decision rule — returns {action, suggested_limit, reason}.
    action ∈ increase | keep | reduce | hold | no_history
    """
    r = record
    on_time_rate = r.installments_on_time / r.installments_due if r.installments_due else None

    if r.loans_written_off:
        return {"action": "hold", "suggested_limit": 0.0,
                "reason": f"{r.loans_written_off} loan(s) written off — no new loan until settled"}
    if r.days_overdue_now > 30:
        return {"action": "hold", "suggested_limit": 0.0,
                "reason": f"An instalment is {r.days_overdue_now} days overdue — clear arrears before a new loan"}
    if not r.installments_due:
        reason = ("First instalment not due yet — review after the first repayments"
                  if r.loans_active else
                  "No repayment history yet — limit comes from the statement analysis")
        return {"action": "no_history", "suggested_limit": current_limit, "reason": reason}

    pct = f"{on_time_rate:.0%} of instalments on time"

    if on_time_rate < 0.7 or r.max_days_late > 30:
        return {"action": "reduce", "suggested_limit": _floor_500(current_limit / 2),
                "reason": f"Only {pct}, up to {r.max_days_late} days late — halve the limit"}

    if on_time_rate >= 0.9 and r.max_days_late <= 7 and r.loans_repaid and not r.days_overdue_now:
        if r.loans_rolled_over:
            return {"action": "keep", "suggested_limit": current_limit,
                    "reason": f"{pct}, but {r.loans_rolled_over} loan(s) were rolled over rather than repaid"}
        target = r.largest_repaid * STEP_UP
        if product_cap:
            target = min(target, product_cap)
        target = _floor_500(target)
        if target > current_limit:
            return {"action": "increase", "suggested_limit": target,
                    "reason": f"{r.loans_repaid} loan(s) repaid, {pct} — "
                              f"step up to 1.5× the largest loan repaid"}
        return {"action": "keep", "suggested_limit": current_limit,
                "reason": f"{r.loans_repaid} loan(s) repaid, {pct} — current limit already "
                          "covers 1.5× the largest loan repaid"}

    if not r.loans_repaid:
        return {"action": "keep", "suggested_limit": current_limit,
                "reason": f"{pct} so far — review again once the first loan is repaid"}
    return {"action": "keep", "suggested_limit": current_limit,
            "reason": f"{pct}, up to {r.max_days_late} days late — keep the limit until repayments are steadier"}


class LimitReviewService:

    @staticmethod
    def track_record(member, today: Optional[date] = None) -> TrackRecord:
        from loans.models.loan_application import LoanApplication
        from loans.models.repayment_schedule import LoanRepaymentSchedule

        today = today or date.today()
        S = LoanApplication.LoanStatus
        loans = LoanApplication.objects.filter(
            applicant=member,
            loan_status__in=[S.DISBURSED, S.ACTIVE, S.CLOSED, S.WRITTEN_OFF],
        )
        rolled_over_ids = set(
            LoanApplication.objects.filter(rolled_over_from__in=loans)
            .values_list("rolled_over_from_id", flat=True)
        )
        repaid = loans.filter(loan_status=S.CLOSED).exclude(id__in=rolled_over_ids)

        record = TrackRecord(
            loans_repaid=repaid.count(),
            loans_active=loans.filter(loan_status__in=[S.DISBURSED, S.ACTIVE]).count(),
            loans_written_off=loans.filter(loan_status=S.WRITTEN_OFF).count(),
            loans_rolled_over=len(rolled_over_ids),
            largest_repaid=float(repaid.aggregate(m=Max("principal_amount"))["m"] or 0),
        )

        schedule = LoanRepaymentSchedule.objects.filter(loan__in=loans)
        record.penalties_charged = float(schedule.aggregate(s=Sum("penalty_amount"))["s"] or 0)

        due_rows = schedule.filter(
            row_type=LoanRepaymentSchedule.RowType.INSTALLMENT, due_date__lte=today,
        ).values_list("due_date", "paid_on", "is_paid")
        for due_date, paid_on, is_paid in due_rows:
            record.installments_due += 1
            if is_paid:
                late = max(0, ((paid_on or due_date) - due_date).days)
            else:
                late = (today - due_date).days
                record.days_overdue_now = max(record.days_overdue_now, late)
            record.max_days_late = max(record.max_days_late, late)
            if is_paid and late <= GRACE_DAYS:
                record.installments_on_time += 1
        return record

    @staticmethod
    def product_cap() -> Optional[float]:
        from loans.models.loan_product import LoanProduct
        cap = LoanProduct.objects.filter(is_active=True).aggregate(m=Max("max_amount"))["m"]
        return float(cap) if cap else None

    @classmethod
    def review(cls, member, today: Optional[date] = None) -> dict:
        record = cls.track_record(member, today)
        current = float(member.loan_limit or Decimal("0"))
        result = decide(record, current, cls.product_cap())
        on_time_rate = (record.installments_on_time / record.installments_due
                        if record.installments_due else None)
        return {
            **result,
            "current_limit": current,
            "on_time_rate":  on_time_rate,
            "track_record":  asdict(record),
        }
