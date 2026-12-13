# loans/serializers/loan_detail_serializer.py
from decimal import Decimal

from django.db.models import Sum
from rest_framework import serializers

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication, BALANCE_REMAINING_EXPR
from loans.models.repayment_schedule import LoanRepaymentSchedule


class LoanScheduleRowSerializer(serializers.ModelSerializer):
    month  = serializers.SerializerMethodField()
    total  = serializers.DecimalField(source="amount_due", max_digits=14, decimal_places=2)
    status = serializers.SerializerMethodField()

    class Meta:
        model  = LoanRepaymentSchedule
        fields = ["month", "total", "amount_paid", "penalty_amount", "status", "due_date"]

    def get_month(self, obj):
        return obj.due_date.strftime("%b %Y")

    def get_status(self, obj):
        if obj.is_paid:
            return "paid"
        if obj.is_overdue:
            return "overdue"
        return "upcoming"


class MemberLoanDetailSerializer(serializers.ModelSerializer):
    id      = serializers.CharField(source="application_ref")
    # Numeric pk — the mobile app's repay endpoint takes it (/portal/loans/<pk>/repay/request/).
    loan_id = serializers.IntegerField(source="pk", read_only=True)
    type    = serializers.CharField(source="loan_product.name")
    status  = serializers.CharField(source="loan_status")
    interest = serializers.DecimalField(source="interest_rate", max_digits=6, decimal_places=2)

    balance          = serializers.SerializerMethodField()
    monthlyRepayment = serializers.SerializerMethodField()
    nextDue          = serializers.SerializerMethodField()
    nextDueAmount    = serializers.SerializerMethodField()
    # Full cost, plainly (Google Play expects loan costs to be clear to the
    # borrower): what period the rate is for, the total to repay, the term.
    interestPeriod   = serializers.SerializerMethodField()
    totalRepayment   = serializers.DecimalField(source="total_repayment", max_digits=14, decimal_places=2, read_only=True)
    termLabel        = serializers.CharField(source="term_label", read_only=True)
    term             = serializers.SerializerMethodField()
    progress         = serializers.SerializerMethodField()
    guarantors       = serializers.SerializerMethodField()
    schedule         = serializers.SerializerMethodField()
    transactions     = serializers.SerializerMethodField()

    class Meta:
        model  = LoanApplication
        fields = [
            "id", "loan_id", "type", "principal_amount", "outstanding_balance",
            "balance", "monthlyRepayment", "nextDue", "nextDueAmount",
            "interestPeriod", "totalRepayment", "termLabel",
            "disbursement_date", "due_date", "term", "interest",
            "status", "progress", "guarantors", "schedule", "transactions",
        ]

    def get_balance(self, loan) -> Decimal:
        """
        Aggregate unpaid balance from the schedule.
        balance_remaining is a @property — use BALANCE_REMAINING_EXPR for ORM aggregation.
        """
        result = (
            loan.repayment_schedule
            .filter(is_paid=False)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .aggregate(total=Sum("bal"))
        )
        return result["total"] or Decimal("0.00")

    def get_monthlyRepayment(self, loan) -> Decimal:
        first = loan.repayment_schedule.order_by("installment_number").first()
        return first.amount_due if first else Decimal("0.00")

    def get_nextDue(self, loan):
        next_row = (
            loan.repayment_schedule
            .filter(is_paid=False)
            .order_by("due_date")
            .first()
        )
        return next_row.due_date if next_row else None

    def get_nextDueAmount(self, loan) -> Decimal:
        """What's still owed on the next unpaid instalment (after any part
        payment) — the same figure Home shows, and the Pay screen's default."""
        next_row = loan.repayment_schedule.filter(is_paid=False).order_by("due_date").first()
        return next_row.balance_remaining if next_row else Decimal("0.00")

    def get_interestPeriod(self, loan) -> str:
        """loan | day | week | month | year — what period interest is quoted for."""
        return loan.loan_product.interest_rate_period if loan.loan_product_id else "loan"

    def get_term(self, loan) -> str:
        count = loan.repayment_schedule.count()
        return f"{count} installments"

    def get_progress(self, loan) -> int:
        total = loan.repayment_schedule.count()
        paid  = loan.repayment_schedule.filter(is_paid=True).count()
        return int((paid / total) * 100) if total else 0

    def get_schedule(self, loan):
        qs = loan.repayment_schedule.order_by("due_date")
        return LoanScheduleRowSerializer(qs, many=True).data

    def get_transactions(self, loan):
        qs = (
            GeneralLedger.objects
            .filter(loan_application=loan)
            .order_by("-transaction_date")
        )
        return [
            {
                "date":    tx.transaction_date.date(),
                "type":    tx.transaction_type,
                "amount":  tx.amount,
                "ref":     tx.reference,
                "balance": tx.balance_after,
            }
            for tx in qs
        ]

    def get_guarantors(self, loan):
        return list(loan.guarantors.values_list("full_name", flat=True))