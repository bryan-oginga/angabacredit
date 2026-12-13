# members/services/member_dashboard_service.py
from decimal import Decimal
from django.utils.timezone import now as timezone_now
from django.db import models
from django.db.models import Sum

from finance.models.general_ledger import GeneralLedger
from portal.labels import client_label
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.models.loan_application import LoanApplication, BALANCE_REMAINING_EXPR
from members.services.credit_score_engine import CreditScoreEngine


class MemberDashboardService:
    """
    Aggregates data across bounded contexts for the portal dashboard UI.
    """

    # The model's own list — the hand-copied one here was missing ACTIVE,
    # the status a disbursed loan actually sits in, so running loans
    # counted as 0.
    ACTIVE_STATUSES = LoanApplication.ACTIVE_STATUSES

    def __init__(self, member):
        self.member = member
        self.credit_engine = CreditScoreEngine()
        self._member_loan_ids = self._resolve_loan_ids()

    def _resolve_loan_ids(self) -> list:
        return list(
            LoanApplication.objects
            .filter(applicant=self.member)
            .values_list("id", flat=True)
        )

    def loan_balance(self) -> Decimal:
        """Sum of all unpaid balance_remaining across this member's loans."""
        if not self._member_loan_ids:
            return Decimal("0.00")

        result = (
            LoanRepaymentSchedule.objects
            .filter(loan_id__in=self._member_loan_ids, is_paid=False)
            .annotate(bal=BALANCE_REMAINING_EXPR)   # ✅ import from loan_application
            .aggregate(total=Sum("bal"))
        )
        return result["total"] or Decimal("0.00")

    def active_loans(self) -> int:
        return LoanApplication.objects.filter(
            applicant=self.member,
            loan_status__in=self.ACTIVE_STATUSES,
        ).count()

    def upcoming_payment(self) -> dict | None:
        if not self._member_loan_ids:
            return None

        today    = timezone_now().date()
        schedule = (
            LoanRepaymentSchedule.objects
            .filter(
                loan_id__in=self._member_loan_ids,
                is_paid=False,
                due_date__gte=today,
            )
            .order_by("due_date")
            .select_related("loan")
            .first()
        )

        if not schedule:
            return None

        return {
            "amount":   schedule.balance_remaining,   # @property — fine here (single row)
            "due_date": schedule.due_date,
            "loan_ref": schedule.loan.application_ref,
        }

    def recent_transactions(self) -> list:
        recent_entries = (GeneralLedger.objects.filter(member=self.member).order_by("-id")[:5] )
        
        # "type" is from the member's side, same rule as the statement
        # (portal StatementLineSerializer): a platform DEBIT (e.g. a
        # disbursement) is money IN for the member.
        return [
            {
                "date":             tx.transaction_date.date(),
                "type":             "credit" if tx.entry_type == GeneralLedger.EntryType.DEBIT else "debit",
                "transaction_type": tx.transaction_type,
                "amount":           tx.amount,
                "description":      client_label(tx),
                "reference":        tx.reference,
            }
            for tx in recent_entries
        ]

    def credit_score(self) -> dict:
        return {"score": 70, "max": 100}

    def snapshot(self) -> dict:
        cs = self.credit_score()
        return {
            "loan_balance":         self.loan_balance(),
            "active_loans":         self.active_loans(),
            "loan_limit":           self.member.loan_limit,
            "credit_score":         cs["score"],
            "credit_max":           cs["max"],
            "upcoming_payment":     self.upcoming_payment(),
            "recent_transactions":  self.recent_transactions(),
        }