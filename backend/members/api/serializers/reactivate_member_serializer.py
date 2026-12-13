from rest_framework import serializers
from members.models.member import Member


class ReactivateMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Member
        fields = ["is_activated", "activated_at", "deactivated_at"]
        read_only_fields = ["is_activated", "activated_at", "deactivated_at"]

    def validate(self, attrs):
        if self.instance.is_activated:
            raise serializers.ValidationError("Client is already active.")
        if self.instance.deactivated_at is None:
            raise serializers.ValidationError(
                "Client has never been activated — use the activate endpoint instead."
            )
        return attrs

    def update(self, instance, validated_data):
        from members.services.member_deactivation_service import MemberDeactivationService
        from django.db import connection, transaction as db_transaction

        schema = connection.schema_name
        result = MemberDeactivationService.reactivate(instance)
        temp_password = result["temp_password"]

        db_transaction.on_commit(
            lambda: self._queue_notification(instance.id, schema, temp_password)
        )
        return result["member"]

    @staticmethod
    def _queue_notification(member_id: int, schema: str, temp_password):
        from members.tasks.activation_notification import send_activation_notifications
        send_activation_notifications.apply_async(
            args=[member_id, schema],
            kwargs={"temp_password": temp_password},
            countdown=2,
        )
