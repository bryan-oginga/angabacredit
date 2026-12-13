from rest_framework import serializers
from loans.models.loan_application import LoanApplication


class LoanApplicationReportSerializer(serializers.ModelSerializer):
    applicant_name = serializers.CharField(source="applicant.full_name", read_only=True)
    loan_product_name = serializers.CharField(source="loan_product.name", read_only=True)

    class Meta:
        model = LoanApplication
        fields = [
            "id",
            "application_ref",
            "applicant_name",
            "loan_product_name",
            "principal_amount",
            "interest_rate",
            "loan_status",
            "application_date",
            "approval_date",
            "disbursement_date",
            "outstanding_balance",
            "total_repayment",
        ]
