from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger


class RecentTransactionSerializer(serializers.ModelSerializer):
    transaction_type = serializers.CharField(source="get_transaction_type_display")
    entry_type = serializers.CharField(source="get_entry_type_display")
    # Plain names ("Repayment"), not how staff recorded it ("Manual repayment via CASH").
    label = serializers.SerializerMethodField()
    member_name = serializers.SerializerMethodField()
    loan_ref = serializers.CharField(source="loan_application.application_ref", default=None, read_only=True)

    def get_label(self, obj):
        from portal.labels import client_label
        return client_label(obj)

    def get_member_name(self, obj):
        member = getattr(obj, "member", None)
        return getattr(member, "full_name", None) if member else None

    class Meta:
        model = GeneralLedger
        fields = [
            "label",
            "member_name",
            "loan_ref",
            "id",
            "transaction_date",
            "transaction_type",
            "entry_type",
            "amount",
            "description",
            "reference",
        ]
