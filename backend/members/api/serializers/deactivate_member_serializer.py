from rest_framework import serializers
from members.models.member import Member


class DeactivateMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Member
        fields = ["is_activated", "deactivated_at"]
        read_only_fields = ["is_activated", "deactivated_at"]

    def validate(self, attrs):
        if not self.instance.is_activated:
            raise serializers.ValidationError("Client is already deactivated.")
        return attrs

    def update(self, instance, validated_data):
        from members.services.member_deactivation_service import MemberDeactivationService
        return MemberDeactivationService.deactivate(instance)
