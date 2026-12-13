from rest_framework import serializers
from subscriptions.models.client_subscription import ClientSubscription


class SubscriptionInfoSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source='plan.name', read_only=True)
    # What the tenant pays a month — an agreed discount included.
    plan_monthly_price = serializers.SerializerMethodField()
    # List price before any agreed discount, in what this lender pays in.
    full_monthly_price = serializers.SerializerMethodField()
    discount_active = serializers.BooleanField(read_only=True)
    discount_ends_on = serializers.DateField(read_only=True)
    plan_description = serializers.CharField(source='plan.description', read_only=True)
    pending_plan_name = serializers.CharField(source='pending_plan.name', read_only=True, default=None)
    # What a renewal costs a month — the pending plan's price once a downgrade is scheduled.
    renewal_monthly_price = serializers.SerializerMethodField()
    account_number = serializers.SerializerMethodField()

    class Meta:
        model = ClientSubscription
        fields = [
            'id', 'plan_name', 'plan_monthly_price', 'plan_description',
            'start_date', 'end_date', 'next_billing_date',
            'subscription_status', 'is_trial', 'is_cancelled',
            'pending_plan_name', 'pending_plan_date', 'renewal_monthly_price',
            'account_number', 'full_monthly_price', 'currency', 'discount_active', 'discount_ends_on',
        ]

    def get_full_monthly_price(self, obj):
        return str(obj.plan.price_in(obj.currency, "monthly"))

    def get_plan_monthly_price(self, obj):
        return str(obj.monthly_price_for(obj.plan))

    def get_renewal_monthly_price(self, obj):
        return str(obj.monthly_price_for(obj.renewal_plan))

    def get_account_number(self, obj):
        client = self.context.get('client')
        return client.account_number if client else None
