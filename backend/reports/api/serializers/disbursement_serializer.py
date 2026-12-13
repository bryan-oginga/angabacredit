from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger


class LoanDisbursementReportSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    membership_number = serializers.CharField(source="member.membership_number", read_only=True)
    loan_reference = serializers.CharField(source="loan_application.application_ref", read_only=True)
    approved_amount = serializers.DecimalField(
        source="loan_application.total_repayment",
        max_digits=18,
        decimal_places=2,
        read_only=True,
    )
    disbursed_amount = serializers.DecimalField(
        source="amount",
        max_digits=18,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = GeneralLedger
        fields = [
            "id",
            "membership_number",
            "member_name",
            "loan_reference",
            "approved_amount",
            "disbursed_amount",
            "transaction_date",
            "mpesa_receipt",
            "reference",
            "description",
            "ledger_origin",
            "created_at",
        ]
        read_only_fields = fields
