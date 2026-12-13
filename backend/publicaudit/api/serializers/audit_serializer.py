from rest_framework import serializers
from publicaudit.models.audit_log import PublicAuditLog


class PublicAuditLogSerializer(serializers.ModelSerializer):
    user_full_name = serializers.SerializerMethodField()
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    content_type_name = serializers.SerializerMethodField()
    tenant_schema = serializers.SerializerMethodField()

    class Meta:
        model = PublicAuditLog
        fields = [
            'id',
            'category',
            'category_display',
            'action',
            'action_display',
            'user',
            'user_full_name',
            'content_type',
            'content_type_name',
            'object_id',
            'tenant_schema',
            'ip_address',
            'user_agent',
            'session_key',
            'metadata',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']

    def get_user_full_name(self, obj):
        if obj.user:
            return f"{obj.user.first_name} {obj.user.last_name}".strip() or obj.user.email
        return "Anonymous"

    def get_content_type_name(self, obj):
        return obj.content_type.model if obj.content_type else None

    def get_tenant_schema(self, obj):
        """
        Lifecycle events log against a clients.Client content object —
        surface the schema_name directly so the admin UI can link back to
        the tenant without a second lookup.

        object_id is a UUIDField (this model also logs UUID-keyed content
        types), but Client uses an integer PK — resolving content_object
        for a Client-linked row raises (Client.objects.get(pk=<UUID>) can't
        adapt a UUID into an integer column) and previously 500'd the whole
        list. Fall back to a direct, correctly-typed lookup instead of the
        GenericForeignKey descriptor.
        """
        if not obj.content_type or obj.object_id is None:
            return None
        if obj.content_type.model != "client":
            try:
                return getattr(obj.content_object, "schema_name", None)
            except Exception:
                return None
        try:
            from clients.models.client import Client
            return Client.objects.filter(pk=obj.object_id.int).values_list("schema_name", flat=True).first()
        except Exception:
            return None


class PublicAuditLogStatsSerializer(serializers.Serializer):
    total_logs = serializers.IntegerField()
    logs_by_category = serializers.DictField()
    logs_by_action = serializers.DictField()
    recent_activities = serializers.ListField()
    activity_trends = serializers.ListField()
    total_logins = serializers.IntegerField()
    total_logouts = serializers.IntegerField()
    failed_attempts = serializers.IntegerField()
