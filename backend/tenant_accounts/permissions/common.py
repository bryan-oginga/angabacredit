"""
Tenant Context Permissions (Layer B)

Purpose:
- Ensure request is authenticated
- Ensure request belongs to the correct tenant
- Attach TenantUser to request

This file does NOT handle business permissions.
"""

from rest_framework import permissions
import logging

logger = logging.getLogger(__name__)


# ============================================================================
# CORE TENANT CONTEXT PERMISSIONS
# ============================================================================

class IsTenantUser(permissions.BasePermission):
    """
    Ensures:
    - User is authenticated (Layer A already happened)
    - User belongs to the current tenant schema

    This protects tenant isolation.
    """

    def has_permission(self, request, view):
        user = getattr(request, "user", None)

        # 🚫 Not authenticated
        if not user or not user.is_authenticated:
            return False

        # 🚫 No tenant context (middleware should have set this)
        if not hasattr(request, "tenant"):
            logger.warning("Request missing tenant context")
            return False

        # ✅ Ensure user belongs to this tenant
        return (
            user.tenant_id == request.tenant.schema_name
            and user.is_active
        )


class HasTenantProfile(permissions.BasePermission):
    """
    Attaches TenantUser to request.

    This is the MOST IMPORTANT bridge between:
        GlobalUser (auth)
        TenantUser (authorization)

    After this:
        request.tenant_user is guaranteed
    """

    def has_permission(self, request, view):
        user = getattr(request, "user", None)

        # 🚫 Not authenticated
        if not user or not user.is_authenticated:
            return False

        try:
            # ✅ Fetch active tenant profile
            tenant_user = user.tenant_profiles.filter(
                is_active=True
            ).first()

            if not tenant_user:
                logger.warning(f"No active TenantUser for {user}")
                return False

            # ✅ Attach to request (CRITICAL STEP)
            request.tenant_user = tenant_user
            return True

        except Exception as e:
            logger.error(f"Error fetching TenantUser: {e}")
            return False


