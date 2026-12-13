from rest_framework import serializers
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.plan_features import Feature, PlanFeature


class FeatureSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feature
        fields = ["id", "code", "name", "description"]


class PlanFeatureSerializer(serializers.ModelSerializer):
    feature = FeatureSerializer(read_only=True)
    feature_id = serializers.PrimaryKeyRelatedField(
        queryset=Feature.objects.all(), source="feature", write_only=True
    )

    class Meta:
        model = PlanFeature
        fields = ["id", "feature", "feature_id", "is_included"]


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    features = PlanFeatureSerializer(many=True, read_only=True)
    feature_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        help_text="List of Feature IDs to attach to this plan (all included by default)"
    )

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id", "name", "description",
            "monthly_price", "yearly_price", "monthly_price_usd", "yearly_price_usd",
            "billing_cycle", "duration_days",
            "is_trial", "is_active",
            "features", "feature_ids",
        ]

    def create(self, validated_data):
        feature_ids = validated_data.pop("feature_ids", [])
        plan = SubscriptionPlan.objects.create(**validated_data)

        for fid in feature_ids:
            try:
                feature = Feature.objects.get(id=fid)
                PlanFeature.objects.create(plan=plan, feature=feature, is_included=True)
            except Feature.DoesNotExist:
                pass

        return plan

    def update(self, instance, validated_data):
        feature_ids = validated_data.pop("feature_ids", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if feature_ids is not None:
            # Replace all plan features
            PlanFeature.objects.filter(plan=instance).delete()
            for fid in feature_ids:
                try:
                    feature = Feature.objects.get(id=fid)
                    PlanFeature.objects.create(plan=instance, feature=feature, is_included=True)
                except Feature.DoesNotExist:
                    pass

        return instance

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep["feature_count"] = instance.features.filter(is_included=True).count()
        return rep


class SubscriptionPlanListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list view"""
    feature_count = serializers.SerializerMethodField()
    features = PlanFeatureSerializer(many=True, read_only=True)

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id", "name", "description",
            "monthly_price", "yearly_price", "monthly_price_usd", "yearly_price_usd",
            "billing_cycle", "duration_days",
            "is_trial", "is_active",
            "feature_count", "features",
        ]

    def get_feature_count(self, obj):
        return obj.features.filter(is_included=True).count()