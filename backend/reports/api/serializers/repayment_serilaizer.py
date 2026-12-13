from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger


class LoanRepaymentReportSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)
    membership_number = serializers.CharField(source="member.membership_number", read_only=True)

    application_refference = serializers.CharField(
        source="loan_application.application_ref",
        read_only=True
    )

    repaid_amount = serializers.DecimalField(
        source="amount",
        max_digits=18,
        decimal_places=2,
        read_only=True
    )

    payment_channel = serializers.CharField(
        source="c2b_transaction.channel",
        read_only=True
    )

    class Meta:
        model = GeneralLedger
        fields = [
            "id",

            # member
            "membership_number",
            "member_name",

            # loan
            "application_refference",

            # repayment
            "repaid_amount",
            "transaction_date",
            "mpesa_receipt",
            "payment_channel",
            "reference",
            "description",

            # audit
            "ledger_origin",
            "created_at",
        ]
        read_only_fields = fields
