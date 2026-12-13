from rest_framework.permissions import BasePermission
import logging

logger = logging.getLogger('members')


def _tenant_user(request):
    tenant_user = getattr(request, "tenant_user", None)
    if tenant_user is None and getattr(request, "user", None) and request.user.is_authenticated:
        tenant_user = getattr(request.user, "tenant_profile", None)
    return tenant_user


class TenantPolicyPermission(BasePermission):

    required_app = None
    required_action = None

    def has_permission(self, request, view):
        tenant_user = _tenant_user(request)

        # 🚫 No tenant context → deny immediately
        if not tenant_user:
            logger.warning("Permission denied: No tenant_user attached to request")
            return False

        # 🚫 Missing configuration in subclass → developer error
        if not self.required_app or not self.required_action:
            logger.error("Permission class missing required_app or required_action")
            return False

        # ✅ Per-staff-member grants (TenantUser.permissions), not ROLE_POLICY
        return tenant_user.has_module_perm(self.required_app, self.required_action)


# HEAD/OPTIONS follow GET.
_DEFAULT_METHOD_ACTIONS = {"GET": "view", "POST": "add", "PUT": "change", "PATCH": "change", "DELETE": "delete"}


class ModulePermission(BasePermission):
    """
    Use can() below rather than subclassing. Grants access when the tenant
    user holds `action` on `module` — or, with method_actions, whichever
    action the request's HTTP method maps to. An action may be a tuple,
    meaning any one of them is enough.
    """
    module = None
    action = None
    method_actions = None
    message = "You don't have permission to do this. Ask your administrator for access."

    def _action_for(self, request):
        if self.action:
            return self.action
        method = "GET" if request.method in ("HEAD", "OPTIONS") else request.method
        return (self.method_actions or _DEFAULT_METHOD_ACTIONS).get(method)

    def has_permission(self, request, view):
        tenant_user = _tenant_user(request)
        if tenant_user is None or tenant_user.role == "member":
            return False
        request.tenant_user = tenant_user       # views read it; only some other permission classes set it
        action = self._action_for(request)
        if action is None:
            return False
        actions = action if isinstance(action, (tuple, list)) else (action,)
        return any(tenant_user.has_module_perm(self.module, a) for a in actions)


def can(module, action=None, **method_actions):
    """
    Factory — returns a permission class bound to a module from
    PERMISSION_CATALOG.

        can("reports", "view")                     # one action, any method
        can("expenses", GET="view", POST="add")    # by HTTP method
        can("loans")                               # GET view, POST add, PUT/PATCH change, DELETE delete
    """
    return type(f"Can_{module}", (ModulePermission,), {
        "module": module,
        "action": action,
        "method_actions": method_actions or None,
    })


class CanExportReport(BasePermission):
    """
    Report endpoints: a download (?format=excel|pdf|csv) also needs
    reports.export; viewing on screen only needs that report's own permission.
    """
    message = "You can view this report but not export it. Ask your administrator."

    def has_permission(self, request, view):
        fmt = (request.query_params.get("format") or request.query_params.get("export") or "").lower()
        if fmt not in ("excel", "xlsx", "pdf", "csv"):
            return True
        tenant_user = _tenant_user(request)
        return tenant_user is not None and tenant_user.has_module_perm("reports", "export")
