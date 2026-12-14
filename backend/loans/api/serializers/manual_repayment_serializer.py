# loans/api/serializers/manual_repayment_serializer.py
from decimal import Decimal

from rest_framework import serializers


class ManualRepaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2,
        min_value=Decimal("0.01"),
    )
    payment_date = serializers.DateField()
    payment_method = serializers.ChoiceField(choices=["mpesa", "airtel", "bank", "cash"])
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ManualRepaymentResponseSerializer(serializers.Serializer):
    loan_status       = serializers.CharField()
    outstanding_balance = serializers.DecimalField(max_digits=14, decimal_places=2)
    is_closed         = serializers.BooleanField()
