from rest_framework import serializers
from loans.models.loan_repayment import LoanRepayment


class LoanRepaymentSerializer(serializers.ModelSerializer):
    loan_application = serializers.IntegerField(source="loan.id", read_only=True)
    loan_ref         = serializers.CharField(source="loan.application_ref", read_only=True)
    loan_product     = serializers.CharField(source="loan.loan_product.name", read_only=True)
    date             = serializers.DateTimeField(source="repayment_date", read_only=True)
    type             = serializers.SerializerMethodField()
    method           = serializers.CharField(source="repayment_method", read_only=True)
    notes            = serializers.SerializerMethodField()

    class Meta:
        model  = LoanRepayment
        fields = ["id", "loan_application", "loan_ref", "loan_product", "date", "amount", "type", "method", "reference", "notes"]

    def get_type(self, obj):
        return "Repayment"

    def get_notes(self, obj):
        return None
