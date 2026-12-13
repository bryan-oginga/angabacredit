from rest_framework import serializers

class MpesaC2BCallbackSerializer(serializers.Serializer):
    TransactionType = serializers.CharField()
    TransID = serializers.CharField()
    TransTime = serializers.CharField()
    TransAmount = serializers.DecimalField(max_digits=10, decimal_places=2)
    BusinessShortCode = serializers.CharField()
    BillRefNumber = serializers.CharField(required=False, allow_blank=True)
    InvoiceNumber = serializers.CharField(required=False, allow_blank=True)
    OrgAccountBalance = serializers.DecimalField(max_digits=15, decimal_places=2, required=False)
    ThirdPartyTransID = serializers.CharField(required=False, allow_blank=True)
    MSISDN = serializers.CharField()
    FirstName = serializers.CharField(required=False, allow_blank=True)
    MiddleName = serializers.CharField(required=False, allow_blank=True)
    LastName = serializers.CharField(required=False, allow_blank=True)
