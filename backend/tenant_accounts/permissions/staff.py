from rest_framework.permissions import BasePermission
import logging

logger = logging.getLogger(__name__)


class IsBusinessAdmin(BasePermission):
    """Allows access only to users with the business_admin role."""

    def has_permission(self, request, view):
        tenant_user = getattr(request, "tenant_user", None)
        if not tenant_user:
            logger.warning("IsBusinessAdmin: no tenant_user on request")
            return False
        allowed = tenant_user.role == "business_admin"
        if not allowed:
            logger.warning(
                "IsBusinessAdmin: denied for role=%s user=%s",
                tenant_user.role,
                getattr(request.user, "email", "?"),
            )
        return allowed
