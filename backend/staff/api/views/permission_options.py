from rest_framework.views import APIView
from rest_framework.response import Response

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin
from tenant_accounts.models.tenant_user import TenantUser
from tenant_accounts.policy.role_policy import (
    ADMIN_ONLY_AREAS, ADMIN_RIGHT_FEATURES, ADMIN_RIGHTS, NEW_ADMIN_RESTRICTIONS, PERMISSION_CATALOG,
    get_role_permission_defaults,
)


class PermissionOptionsView(APIView):
    """
    GET /api/v1/staff/permission-options/

    Powers the "Permissions" step of the Add/Edit Staff forms: every module
    a business_admin can grant, the actions that apply to each, and each
    role's default selection (used to pre-fill the matrix and for "reset to
    role default").
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request):
        return Response({
            "modules": [
                {
                    "key": m["key"],
                    "label": m["label"],
                    "description": m["description"],
                    "feature": m["feature"],
                    "actions": [{"key": a, "label": label} for a, label in m["actions"]],
                }
                for m in PERMISSION_CATALOG
            ],
            "admin_only": ADMIN_ONLY_AREAS,
            # Rights an individual admin can be denied (TenantUser.admin_restrictions).
            "admin_rights": [{"key": k, "label": label, "description": d, "feature": ADMIN_RIGHT_FEATURES.get(k)}
                             for k, label, d in ADMIN_RIGHTS],
            # A new admin starts without these until switched on.
            "new_admin_restrictions": NEW_ADMIN_RESTRICTIONS,
            "can_manage_admins": request.tenant_user.can_manage_admins,
            "role_defaults": {
                role: get_role_permission_defaults(role)
                for role, _ in TenantUser.ROLE_CHOICES
                if role != "member"
            },
        })
