from rest_framework import serializers


class AllTransactionsSerializer(serializers.Serializer):
    id = serializers.CharField()
    direction = serializers.CharField()        # IN / OUT
    channel = serializers.CharField()          # MPESA
    flow = serializers.CharField()             # C2B / B2C
    purpose = serializers.CharField()          # REPAYMENT / DISBURSEMENT

    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    status = serializers.CharField()

    member_name = serializers.CharField(allow_null=True)
    loan_reference = serializers.CharField(allow_null=True)

    phone_number = serializers.CharField()
    transaction_ref = serializers.CharField(allow_null=True)

    completed_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()



    
