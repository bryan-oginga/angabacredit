from rest_framework import serializers
from clients.models.client import Client
from clients.models.client_profile import ClientProfile


class ClientListSerializer(serializers.ModelSerializer):
    """
    Lightweight serializer for the clients list/table page.
    Returns only what the table needs — no heavy nesting.
    """

    profile_logo        = serializers.SerializerMethodField()
    plan_name           = serializers.SerializerMethodField()
    subscription_status = serializers.SerializerMethodField()
    is_trial            = serializers.SerializerMethodField()
    trial_expired       = serializers.SerializerMethodField()
    suspended_by_email  = serializers.SerializerMethodField()
    activity_status     = serializers.SerializerMethodField()

    class Meta:
        model  = Client
        fields = [
            "id",
            "account_number",
            "organization_code",
            "organization_name",
            "subdomain",
            "schema_name",
            "organization_email",
            "phone_number",
            "first_name",
            "last_name",
            "status",
            "is_active",
            "mobile_app_enabled",
            "profile_logo",
            "plan_name",
            "subscription_status",
            "is_trial",
            # Lifecycle fields for React dashboard controls
            "suspended_at",
            "suspension_reason",
            "suspension_note",
            "suspended_by_email",
            "trial_ends_at",
            "trial_expired",
            "grace_period_ends_at",
            "schema_deletion_scheduled_at",
            "created_at",
            # Activity tracking
            "last_activity_at",
            "last_activity_actor",
            "last_activity_channel",
            "last_activity_user",
            "last_activity_blocked",
            "activity_status",
        ]

    def get_profile_logo(self, obj):
        profile = getattr(obj, "profile", None)
        if profile and profile.logo:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(profile.logo.url)
            return profile.logo.url
        return None

    def get_plan_name(self, obj):
        sub = getattr(obj, "subscription", None)
        return sub.plan.name if sub else None

    def get_subscription_status(self, obj):
        # Computed live: subscription_status is only recalculated in
        # ClientSubscription.save(), and nothing re-saves a trial subscription
        # after creation, so the stored value goes stale once end_date passes.
        sub = getattr(obj, "subscription", None)
        if not sub:
            return None
        if sub.is_cancelled:
            return "cancelled"
        # A trial's real end is Client.trial_ends_at (what auto-suspension
        # uses); the subscription's end_date can lag behind an extension.
        if sub.is_trial and obj.trial_ends_at:
            return "expired" if obj.is_trial_expired else sub.subscription_status
        if sub.has_expired():
            return "expired"
        return sub.subscription_status

    def get_is_trial(self, obj):
        sub = getattr(obj, "subscription", None)
        return sub.is_trial if sub else False

    def get_trial_expired(self, obj):
        return obj.is_trial_expired

    def get_suspended_by_email(self, obj):
        return getattr(obj.suspended_by, "email", None)

    def get_activity_status(self, obj):
        return obj.activity_status

