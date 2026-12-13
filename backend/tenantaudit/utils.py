import uuid

from .models import TenantAuditLog
from django.contrib.contenttypes.models import ContentType


def get_client_ip(request):
    """Extract client IP address from request"""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip


def log_audit(
    category,
    action,
    user=None,
    request=None,
    content_object=None,
    metadata=None
):
    """
    Create an audit log entry
    
    Args:
        category: One of the CATEGORY_CHOICES ('access', 'security', 'member', 'loan', 'admin', 'system')
        action: One of the ACTION_CHOICES ('view', 'create', 'update', 'delete', etc.)
        user: User object (optional)
        request: Django request object (optional)
        content_object: The object being acted upon (optional)
        metadata: Additional data as dict (optional)
    
    Returns:
        TenantAuditLog instance
    """
    log_data = {
        'category': category,
        'action': action,
        'user': user,
        'metadata': metadata or {},
    }
    
    # Extract request information if provided
    if request:
        log_data['ip_address'] = get_client_ip(request)
        log_data['user_agent'] = request.META.get('HTTP_USER_AGENT', '')
        log_data['session_key'] = request.session.session_key if hasattr(request, 'session') else None
    
    # Add content object if provided
    if content_object:
        log_data['content_type'] = ContentType.objects.get_for_model(content_object)
        # object_id is a UUID column; most models have integer keys, which
        # used to make every such call fail (silently, in callers' try/except).
        if isinstance(content_object.pk, uuid.UUID):
            log_data['object_id'] = content_object.pk
        else:
            log_data['metadata'] = {**log_data['metadata'], 'object_pk': content_object.pk}
    
    return TenantAuditLog.objects.create(**log_data)


def log_access(user, action, request, success=True, metadata=None):
    """
    Log access events (login, logout)
    
    Args:
        user: User object
        action: 'login' or 'logout'
        request: Django request object
        success: Boolean indicating if action was successful
        metadata: Additional data
    """
    if metadata is None:
        metadata = {}
    
    metadata['success'] = success
    _activity_for_access(user, action, success, metadata)

    return log_audit(
        category='access',
        action=action,
        user=user,
        request=request,
        metadata=metadata
    )


def log_security(user, action, request, metadata=None):
    """
    Log security events (rate_limit, lock, etc.)
    
    Args:
        user: User object
        action: 'rate_limit', 'lock', etc.
        request: Django request object
        metadata: Additional data
    """
    return log_audit(
        category='security',
        action=action,
        user=user,
        request=request,
        metadata=metadata
    )


def log_member_action(user, action, member, request, metadata=None):
    """
    Log member-related actions
    
    Args:
        user: User performing the action
        action: 'create', 'update', 'delete', 'view'
        member: Member object
        request: Django request object
        metadata: Additional data
    """
    return log_audit(
        category='member',
        action=action,
        user=user,
        request=request,
        content_object=member,
        metadata=metadata
    )


def log_loan_action(user, action, loan, request, metadata=None):
    """
    Log loan-related actions
    
    Args:
        user: User performing the action
        action: 'create', 'update', 'approve', 'reject', etc.
        loan: Loan object
        request: Django request object
        metadata: Additional data
    """
    return log_audit(
        category='loan',
        action=action,
        user=user,
        request=request,
        content_object=loan,
        metadata=metadata
    )


def log_admin_action(user, action, request, content_object=None, metadata=None):
    """
    Log admin actions
    
    Args:
        user: User performing the action
        action: Action type
        request: Django request object
        content_object: Object being acted upon (optional)
        metadata: Additional data
    """
    return log_audit(
        category='admin',
        action=action,
        user=user,
        request=request,
        content_object=content_object,
        metadata=metadata
    )


def log_system_action(action, metadata=None):
    """
    Log system actions (no user required)
    
    Args:
        action: Action type
        metadata: Additional data
    """
    return log_audit(
        category='system',
        action=action,
        metadata=metadata
    )

ACCESS_WORDS = {
    "login": ("Logged in", "Failed login"),
    "login_otp_requested": ("Requested a login code", "Login code request failed"),
    "logout": ("Logged out", "Logged out"),
    "lock": ("Account locked", "Account locked"),
    "password_reset": ("Reset password", "Password reset failed"),
}
FAIL_REASONS = {
    "no_account": "no account with that email", "bad_credentials": "wrong password",
    "deactivated": "account deactivated", "inactive": "account inactive",
    "web_channel_disabled": "web access disabled",
}


def _activity_for_access(user, action, success, metadata):
    """Logins and failures on the Activity Log — the person is the one logging in."""
    words = ACCESS_WORDS.get(action)
    if words is None:
        return
    from tenantaudit.activity import describe_user, log_event
    summary = words[0] if success else words[1]
    reason = FAIL_REASONS.get((metadata or {}).get("reason"))
    if reason:
        summary += f" ({reason})"
    if user is not None:
        actor = describe_user(user)
    else:
        actor = (None, ((metadata or {}).get("email") or "Unknown")[:150], "")
    log_event("access", action if success else f"{action}_failed", summary, actor=actor)
