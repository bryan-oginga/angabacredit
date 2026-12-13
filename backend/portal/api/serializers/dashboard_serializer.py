from rest_framework import serializers


class UpcomingPaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    due_date = serializers.DateField()
    loan_ref = serializers.CharField()


class RecentTransactionSerializer(serializers.Serializer):
    date = serializers.DateField()
    type = serializers.CharField()
    transaction_type = serializers.CharField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    description = serializers.CharField(allow_null=True, allow_blank=True)
    reference = serializers.CharField(allow_null=True, allow_blank=True)


# Mirrors MemberDashboardService.snapshot() — savings/dividends were removed
# from the service with the chama/SACCO split but had been left here as
# required fields, which made every /portal/dashboard/ call raise KeyError.
class DashboardSerializer(serializers.Serializer):
    loan_balance = serializers.DecimalField(max_digits=12, decimal_places=2)
    active_loans = serializers.IntegerField()
    loan_limit = serializers.DecimalField(max_digits=12, decimal_places=2)
    credit_score = serializers.IntegerField()
    credit_max = serializers.IntegerField()
    upcoming_payment = UpcomingPaymentSerializer(allow_null=True)
    recent_transactions = RecentTransactionSerializer(many=True)

    
    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.get('upcoming_payment'):
            data['upcoming_payment'] = None
        return data