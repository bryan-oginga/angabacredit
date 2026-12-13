from rest_framework import serializers
from subscriptions.models.plan_features import Feature, PlanFeature


class FeatureCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feature
        fields = ["id", "code", "name", "description"]
        read_only_fields = ["id", "code"]  # code is auto-generated

    def validate_name(self, value):
        if Feature.objects.filter(name__iexact=value).exists():
            raise serializers.ValidationError("A feature with this name already exists.")
        return value


class FeatureDetailSerializer(serializers.ModelSerializer):
    plan_count = serializers.SerializerMethodField()

    class Meta:
        model = Feature
        fields = ["id", "code", "name", "description", "plan_count"]

    def get_plan_count(self, obj):
        return PlanFeature.objects.filter(feature=obj, is_included=True).count()