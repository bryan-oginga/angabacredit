from rest_framework import serializers
from loans.models.repayment_schedule import LoanRepaymentSchedule
from decimal import Decimal
from loans.models.loan_application import LoanApplication


class LoanApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanApplication
        fields = [
            "principal_amount",
            "interest_rate",
            "loan_status",
        ]


class LoanRepaymentScheduleSerializer(serializers.ModelSerializer):
    outstanding_amount = serializers.SerializerMethodField()
    
    # Flat fields sourced from the FK — no method needed
    principal_amount = serializers.DecimalField(
        source="loan.principal_amount", 
        max_digits=14, decimal_places=2, 
        read_only=True
    )
    interest_rate = serializers.DecimalField(
        source="loan.interest_rate", 
        max_digits=6, decimal_places=2, 
        read_only=True
    )
    loan_status = serializers.CharField(
        source="loan.loan_status", 
        read_only=True
    )

    class Meta:
        model = LoanRepaymentSchedule
        fields = [
            "id",
            "installment_number",
            "due_date",
            "amount_due",
            "penalty_amount",
            "amount_paid",
            "outstanding_amount",
            "paid_on",
            "is_paid",
            "row_type",
            "description",
            "principal_due",
            "interest_due",
            "fee_due",
            "principal_amount",
            "interest_rate",
            "loan_status",
            "reminder_advance_sent_at",
            "reminder_today_sent_at",
        ]

    def get_outstanding_amount(self, obj):
        return (
            obj.amount_due + obj.penalty_amount - obj.amount_paid
        ).quantize(Decimal("0.01"))
