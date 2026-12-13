from rest_framework import serializers
from members.models.member import Member
from django.utils import timezone


class ActivateMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Member
        fields = ["is_activated", "activated_at"]
        read_only_fields = ["is_activated", "activated_at"]

    # The activation rules (fee, KYC, required details) live in
    # MemberActivationService.activation_blockers, which activate() enforces.

    def update(self, instance, validated_data):
        from members.services.member_activation_service import MemberActivationService
        from django.db import connection, transaction as db_transaction

        schema = connection.schema_name
        result = MemberActivationService.activate(instance)
        temp_password = result["temp_password"]

        # Pass temp_password as a kwarg so the task can include it in the notification
        db_transaction.on_commit(
            lambda: self._queue_notification(instance.id, schema, temp_password)
        )
        return result["member"]

    @staticmethod
    def _queue_notification(member_id: int, schema: str, temp_password: str):
        from members.tasks.activation_notification import send_activation_notifications
        send_activation_notifications.apply_async(
            args=[member_id, schema],
            kwargs={"temp_password": temp_password},  # ← kwarg, not positional arg
            countdown=2,
        )