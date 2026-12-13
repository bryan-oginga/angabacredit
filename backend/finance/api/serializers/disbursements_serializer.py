from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger


class DisbursementListSerializer(serializers.ModelSerializer):
    membership_number = serializers.CharField(
        source="member.membership_number", read_only=True
    )
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    loan_id = serializers.IntegerField(source="loan_application.id", read_only=True)
    loan_reference = serializers.CharField(
        source="loan_application.application_ref", read_only=True
    )
    phone_number = serializers.CharField(source="member.phone_number", read_only=True)
    mpesa_receipt = serializers.CharField(source="payment_reference", read_only=True)
    # Normalised status: ledger entries are always completed
    status = serializers.SerializerMethodField()
    transaction_completed_at = serializers.DateTimeField(
        source="transaction_date", read_only=True
    )

    class Meta:
        model = GeneralLedger
        fields = [
            "id",
            "membership_number",
            "member_name",
            "loan_id",
            "loan_reference",
            "amount",
            "mpesa_receipt",
            "reference",
            "ledger_origin",
            "status",
            "phone_number",
            "transaction_completed_at",
            "created_at",
        ]

    def get_status(self, obj):
        return "COMPLETED"
