import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile

logger = logging.getLogger(__name__)


class MyPermissionsView(APIView):
    """
    GET /api/v1/staff/my-permissions/

    Returns the authenticated user's role, their per-module permissions
    ({module: [actions]}, see PERMISSION_CATALOG), and a structured
    breakdown of what they can do per domain.
    The frontend uses this to show/hide nav items and action buttons.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        tenant_user = request.tenant_user
        role = tenant_user.role
        has = tenant_user.has_module_perm

        return Response({
            "role": role,
            "role_display": tenant_user.get_role_display(),
            "allowed_apps": tenant_user.allowed_apps,
            "allowed_actions": tenant_user.allowed_actions,
            "permissions": tenant_user.effective_permissions(),
            "admin_restrictions": list(tenant_user.admin_restrictions or []) if role == "business_admin" else [],
            "can": {
                # Loans
                "approve_loan":    has("loans", "approve"),
                "reject_loan":     has("loans", "reject"),
                "disburse_loan":   has("loans", "disburse"),
                "rollover_loan":   has("loans", "rollover"),
                "add_loan_product":   has("loan_products", "add"),
                "edit_loan_product":  has("loan_products", "change"),
                # Members
                "add_member":        has("members", "add"),
                "edit_member":       has("members", "change"),
                "delete_member":     has("members", "delete"),
                "activate_member":   has("members", "activate"),
                "deactivate_member": has("members", "deactivate"),
                # Staff
                "manage_staff": role == "business_admin",
                "manage_admins": tenant_user.can_manage_admins,
                # Settings / admin-only pages
                "view_settings":    role == "business_admin",
                "view_integrations": role == "business_admin",
                "view_automations": role == "business_admin",
                "view_audit_trail": has("tenantaudit", "view"),
            },
        }, status=status.HTTP_200_OK)
