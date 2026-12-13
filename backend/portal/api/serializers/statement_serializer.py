from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger


class StatementLineSerializer(serializers.ModelSerializer):
    date = serializers.DateTimeField(source="transaction_date")
    label = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()
    category = serializers.SerializerMethodField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    balance = serializers.DecimalField(source="balance_after", max_digits=12, decimal_places=2)
    ref = serializers.CharField(source="reference")

    class Meta:
        model = GeneralLedger
        fields = ["id", "date", "label", "type", "category", "amount", "balance", "ref"]

    def get_label(self, obj):
        # Plain client-facing name, not the staff-written description.
        from portal.labels import client_label
        return client_label(obj)

    def get_type(self, obj):
        """
        Member perspective:
          DEBIT entry  = money leaving platform = inflow to member (e.g. disbursement) → "credit"
          CREDIT entry = money entering platform = outflow from member (e.g. repayment) → "debit"
        """
        return "credit" if obj.entry_type == GeneralLedger.EntryType.DEBIT else "debit"

    def get_category(self, obj):
        mapping = {
            GeneralLedger.TransactionType.REPAYMENT:    "loan",
            GeneralLedger.TransactionType.DISBURSEMENT: "loan",
            GeneralLedger.TransactionType.FEE:          "loan",
            GeneralLedger.TransactionType.REFUND:       "loan",
            GeneralLedger.TransactionType.ADJUSTMENT:   "other",
            GeneralLedger.TransactionType.REVERSAL:     "other",
        }
        return mapping.get(obj.transaction_type, "other")