from rest_framework.permissions import BasePermission


class IsTenantAuthenticated(BasePermission):
    """
    Ensures user is authenticated AND belongs to a tenant.
    """

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and getattr(request, "tenant_user", None) is not None
        )
