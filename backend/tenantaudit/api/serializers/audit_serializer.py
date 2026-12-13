from rest_framework import serializers
from tenantaudit.models.audit_log import TenantAuditLog
from django.contrib.auth import get_user_model

User = get_user_model()


class AuditLogSerializer(serializers.ModelSerializer):
    user_full_name = serializers.SerializerMethodField()
    user_role = serializers.SerializerMethodField()
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    content_type_name = serializers.SerializerMethodField()
    
    class Meta:
        model = TenantAuditLog
        fields = [
            'id',
            'category',
            'category_display',
            'action',
            'action_display',
            'user',
            'user_full_name',
            'user_role',
            'content_type',
            'content_type_name',
            'object_id',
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
        # A failed login for an unknown email still says which email was tried.
        return (obj.metadata or {}).get("email") or "Unknown"

    def get_user_role(self, obj):
        if obj.user and hasattr(obj.user, 'role'):
            return obj.user.role
        return None
    
    def get_content_type_name(self, obj):
        if obj.content_type:
            return obj.content_type.model
        return None


class AccessLogSerializer(serializers.ModelSerializer):
    """Serializer for access-related logs (login, logout, security)"""
    user_full_name = serializers.SerializerMethodField()
    action_display = serializers.SerializerMethodField()
    device_info = serializers.SerializerMethodField()
    
    class Meta:
        model = TenantAuditLog
        fields = [
            'id',
            'action',
            'action_display',
            'user',
            'user_full_name',
            'ip_address',
            'user_agent',
            'device_info',
            'session_key',
            'metadata',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']
    
    def get_user_full_name(self, obj):
        if obj.user:
            return f"{obj.user.first_name} {obj.user.last_name}".strip() or obj.user.email
        return (obj.metadata or {}).get("email") or "Unknown"

    def get_action_display(self, obj):
        label = obj.get_action_display()
        if (obj.metadata or {}).get("success") is False:
            return f"{label} failed"
        return label

    def get_device_info(self, obj):
        if obj.user_agent:
            user_agent = obj.user_agent.lower()
            device_type = 'Desktop'
            browser = 'Unknown'
            
            # Detect device type
            if 'mobile' in user_agent or 'android' in user_agent:
                device_type = 'Mobile'
            elif 'tablet' in user_agent or 'ipad' in user_agent:
                device_type = 'Tablet'
            
            # Detect browser
            if 'chrome' in user_agent:
                browser = 'Chrome'
            elif 'firefox' in user_agent:
                browser = 'Firefox'
            elif 'safari' in user_agent:
                browser = 'Safari'
            elif 'edge' in user_agent:
                browser = 'Edge'
            
            return {
                'device_type': device_type,
                'browser': browser
            }
        return None


class AuditLogStatsSerializer(serializers.Serializer):
    """Serializer for audit log statistics"""
    total_logs = serializers.IntegerField()
    logs_by_category = serializers.DictField()
    logs_by_action = serializers.DictField()
    top_users = serializers.ListField()
    recent_activities = serializers.ListField()
    activity_trends = serializers.ListField()


class AccessLogStatsSerializer(serializers.Serializer):
    """Serializer for access log statistics"""
    total_logins = serializers.IntegerField()
    total_logouts = serializers.IntegerField()
    failed_attempts = serializers.IntegerField()
    locked_accounts = serializers.IntegerField()
    unique_users = serializers.IntegerField()
    top_users = serializers.ListField()
    login_trends = serializers.ListField()