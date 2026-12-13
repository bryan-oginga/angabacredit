from django.utils.deprecation import MiddlewareMixin
from django.db import connection
from django_tenants.utils import get_public_schema_name

from publicaudit.models.audit_log import PublicAuditLog
from tenantaudit.models.audit_log import TenantAuditLog


class RequestAuditMiddleware(MiddlewareMixin):
    """
    Central request audit middleware.
    - Public schema  → PublicAuditLog
    - Tenant schema  → TenantAuditLog

    Schema is already set by APITenantMiddleware before this runs.
    No schema_context switching needed here.
    """

    SKIP_PATH_PREFIXES = ("/static/", "/media/", "/health/", "/favicon.ico")

    def process_response(self, request, response):
        self._audit(request, response)
        return response

    def process_exception(self, request, exception):
        self._audit(request, None, exception=exception)
        return None

    def _audit(self, request, response, exception=None):
        if request.path.startswith(self.SKIP_PATH_PREFIXES):
            return

        user = getattr(request, "user", None)
        is_authenticated = bool(user and user.is_authenticated)

        ip_address   = self._get_client_ip(request)
        user_agent   = request.META.get("HTTP_USER_AGENT", "")
        session_key  = getattr(request.session, "session_key", None)
        status_code  = response.status_code if response else None

        payload = {
            "path":      request.path,
            "method":    request.method,
            "status":    status_code,
            "exception": str(exception) if exception else None,
        }

        category = "system" if exception else "access"
        action   = "error"  if exception else "view"

        # ✅ Schema already set by APITenantMiddleware — just check which one
        is_public = connection.schema_name == get_public_schema_name()

        if is_public:
            PublicAuditLog.objects.create(
                category=category,
                action=action,
                user=user if is_authenticated else None,
                ip_address=ip_address,
                user_agent=user_agent,
                session_key=session_key,
                metadata=payload,
            )
        else:
            # ✅ Already in tenant schema — no schema_context needed
            # user FK resolves to tenant schema User automatically
            TenantAuditLog.objects.create(
                category=category,
                action=action,
                user=user if is_authenticated else None,
                ip_address=ip_address,
                user_agent=user_agent,
                session_key=session_key,
                metadata=payload,
            )

    def _get_client_ip(self, request):
        xff = request.META.get("HTTP_X_FORWARDED_FOR")
        if xff:
            return xff.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR")