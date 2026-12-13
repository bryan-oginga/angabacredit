# loans/api/serializers/rollover_serializer.py
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from loans.models.loan_application import LoanApplication
from loans.services.rollover_service import LoanRolloverService


class RolloverSerializer(serializers.Serializer):
    loan_id       = serializers.IntegerField()
    notes         = serializers.CharField(required=False, allow_blank=True, default="")
    interest_rate = serializers.DecimalField(required=False, allow_null=True, max_digits=6,  decimal_places=2,
                                            min_value=0, max_value=1000)
    legal_fee     = serializers.DecimalField(required=False, allow_null=True, max_digits=12, decimal_places=2)
    duration_days = serializers.IntegerField(required=False, allow_null=True, min_value=1)

    def validate_loan_id(self, value):
        try:
            loan = LoanApplication.objects.get(pk=value)
        except LoanApplication.DoesNotExist:
            raise serializers.ValidationError(f"Loan with id={value} does not exist.")
        self._loan = loan
        return value

    def save(self, **kwargs):
        performed_by = kwargs.get("performed_by")
        try:
            new_loan = LoanRolloverService.rollover(
                original_loan=self._loan,
                notes=self.validated_data.get("notes", ""),
                performed_by=performed_by,
                override_interest_rate=self.validated_data.get("interest_rate"),
                override_legal_fee=self.validated_data.get("legal_fee"),
                override_duration_days=self.validated_data.get("duration_days"),
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"detail": exc.message})
        return new_loan


class RolloverResponseSerializer(serializers.ModelSerializer):
    rolled_over_from = serializers.SerializerMethodField()

    class Meta:
        model = LoanApplication
        fields = [
            'id', 'application_ref', 'loan_status',
            'principal_amount', 'interest_rate', 'legal_fee',
            'due_date', 'application_date', 'rolled_over_from',
        ]

    def get_rolled_over_from(self, obj):
        if obj.rolled_over_from_id:
            return {
                "id": obj.rolled_over_from_id,
                "application_ref": obj.rolled_over_from.application_ref,
            }
        return None