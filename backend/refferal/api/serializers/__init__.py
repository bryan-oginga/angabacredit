from rest_framework import serializers


class ReferredClientSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="pk")
    name = serializers.CharField(source="organization_name")
    email = serializers.EmailField(source="organization_email")
    status = serializers.SerializerMethodField()
    joined_date = serializers.DateTimeField(source="created_at")
    earnings = serializers.SerializerMethodField()

    def get_status(self, client):
        return "active" if hasattr(client, "referral_earning") else "pending"

    def get_earnings(self, client):
        earning = getattr(client, "referral_earning", None)
        return earning.amount if earning else 0


class ReferralStatsSerializer(serializers.Serializer):
    referral_code = serializers.CharField()
    referral_link = serializers.CharField()
    total_referrals = serializers.IntegerField()
    active_referrals = serializers.IntegerField()
    earnings = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=False)
    available_earnings = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=False)
    pending_earnings = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=False)
    recent_referrals = ReferredClientSerializer(many=True)
