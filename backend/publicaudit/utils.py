from .models import PublicAuditLog
from django.contrib.contenttypes.models import ContentType


def get_client_ip(request):
    """Real client IP (nginx's X-Real-IP). The first X-Forwarded-For entry,
    used here before, is whatever the caller sent — audit IPs could be forged."""
    from lendpoint.common.client_ip import get_client_ip as _real_ip
    return _real_ip(request) or None


def log_audit(
    category,
    action,
    user=None,
    request=None,
    content_object=None,
    metadata=None
):
    """
    Create a public-schema audit log entry (super-admin actions, platform
    auth, tenant resolution). Mirrors tenantaudit.utils.log_audit.
    """
    log_data = {
        'category': category,
        'action': action,
        'user': user,
        'metadata': metadata or {},
    }

    if request:
        log_data['ip_address'] = get_client_ip(request)
        log_data['user_agent'] = request.META.get('HTTP_USER_AGENT', '')
        log_data['session_key'] = request.session.session_key if hasattr(request, 'session') else None

    if content_object:
        log_data['content_type'] = ContentType.objects.get_for_model(content_object)
        log_data['object_id'] = content_object.pk

    return PublicAuditLog.objects.create(**log_data)


def log_access(user, action, request, success=True, metadata=None):
    """Log platform-level access events (login, logout) on the public schema."""
    if metadata is None:
        metadata = {}
    metadata['success'] = success

    if action == 'login' and not success:
        action = 'login_failed'

    return log_audit(
        category='auth',
        action=action,
        user=user,
        request=request,
        metadata=metadata,
    )


def log_admin_action(user, action, request, content_object=None, metadata=None):
    """
    Log a super-admin action against a platform object — tenant lifecycle
    changes (suspend/reactivate/archive/delete), trial/grace edits,
    subscription/invoice changes, and similar admin-portal mutations.
    """
    return log_audit(
        category='admin',
        action=action,
        user=user,
        request=request,
        content_object=content_object,
        metadata=metadata,
    )
