from finance.models.general_ledger import GeneralLedger
from rest_framework import serializers



class GeneralLedgerSerializer(serializers.ModelSerializer):
    member = serializers.CharField(source='member.full_name')


    class Meta:
        model = GeneralLedger
        fields = ['id', 'member', 'entry_type', 'transaction_type', 'amount',  'mpesa_receipt', 'description', 'reference','transaction_date', 'created_at', 'created_at',  'is_reconciled', 'balance_before', 'balance_after', 'reconciled_at', ]


    


   