from rest_framework import serializers
from finance.models.general_ledger import GeneralLedger



class RepaymentListSerializer(serializers.ModelSerializer):
    member_id = serializers.IntegerField(source="member.id", read_only=True)
    first_name = serializers.CharField(source="member.first_name", read_only=True)
    middle_name = serializers.CharField(source="member.middle_name", read_only=True)
    last_name = serializers.CharField(source="member.last_name", read_only=True)

    loan_id = serializers.IntegerField(source="loan_application.id",read_only=True )
    loan_reference = serializers.CharField(source="loan_application.application_ref",read_only=True)

    class Meta:
        model = GeneralLedger
        fields = [
            'id',
            'transaction_date',
            'member_id',
            'first_name',
            'middle_name',
            'last_name',
            'loan_id',
            'loan_reference',
            'amount',
            'mpesa_receipt',
            'reference',
            'ledger_origin',
            'transaction_type',
            'is_reconciled',
            'created_at',
        ]