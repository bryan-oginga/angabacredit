from rest_framework import serializers
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from django.db.models import Sum
from decimal import Decimal
from django.db import models


class MemberLoanSerializer(serializers.ModelSerializer):
    monthly_payment = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    product_name = serializers.CharField(source="loan_product.name", read_only=True)
    # For the app's loan card: progress (paid of total) and what's next.
    total_repayment = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    next_due_date = serializers.SerializerMethodField()

    class Meta:
        model = LoanApplication
        fields = [
            "id",
            "application_ref",
            "principal_amount",
            "interest_rate",
            "loan_status",
            "application_date",
            "monthly_payment",
            "balance",
            "product_name",
            "total_repayment",
            "next_due_date",
        ]

    def get_monthly_payment(self, loan):
        """
        Single installment amount (business meaning).
        """
        schedule = (
            LoanRepaymentSchedule.objects
            .filter(loan=loan)
            .order_by("installment_number")
            .first()
        )

        return schedule.amount_due if schedule else Decimal("0.00")

    def get_next_due_date(self, loan):
        row = (
            LoanRepaymentSchedule.objects
            .filter(loan=loan, is_paid=False)
            .order_by("due_date")
            .values_list("due_date", flat=True)
            .first()
        )
        return row

    def get_balance(self, loan):
        """
        Outstanding balance across unpaid installments.
        """
        result = LoanRepaymentSchedule.objects.filter(
            loan=loan,
            is_paid=False,
        ).annotate(
            remaining=models.ExpressionWrapper(
                models.F("amount_due")
                + models.F("penalty_amount")
                - models.F("amount_paid"),
                output_field=models.DecimalField(max_digits=12, decimal_places=2),
            )
        ).aggregate(
            total=models.Sum("remaining")
        )

        return result["total"] or Decimal("0.00")




