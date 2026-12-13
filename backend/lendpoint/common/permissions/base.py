from rest_framework.permissions import BasePermission
import logging

logger = logging.getLogger(__name__)


class RequiresFeature(BasePermission):
    """
    Blocks access unless the tenant's current plan has `feature_key`
    enabled in settings.models.tenant_features.TenantFeatures.

    Fail-open by design (missing key = allowed) — matches
    TenantFeatures.is_enabled(), so a tenant whose features haven't been
    provisioned yet (e.g. mid-onboarding) isn't locked out of everything.
    This makes the check a real server-side gate for plans that have
    been provisioned, not a substitute for billing/contract enforcement.

    Don't subclass directly — use requires_feature(key) below so DRF's
    schema/introspection sees a normal permission class with a fixed key.
    """
    feature_key = None
    message = "This feature is not included in your current plan."

    def has_permission(self, request, view):
        if not self.feature_key:
            return True

        from settings.models.tenant_features import TenantFeatures

        enabled = TenantFeatures.for_tenant().is_enabled(self.feature_key)
        if not enabled:
            self.message = (
                f"'{self.feature_key}' is not included in your current plan. "
                "Upgrade your subscription to access this feature."
            )
        return enabled


def requires_feature(feature_key: str):
    """
    Factory — returns a BasePermission subclass bound to feature_key.
    Usage: permission_classes = [IsAuthenticated, requires_feature("ussd")]
    """
    return type(
        f"Requires_{feature_key}",
        (RequiresFeature,),
        {"feature_key": feature_key},
    )


class IsAuthenticated(BasePermission):
    """User has valid JWT token."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class HasTenantProfile(BasePermission):
    """
    Ensures user has an active TenantUser profile and attaches it to request.
    Runs AFTER IsAuthenticated — request.user is guaranteed valid.
    """
    def has_permission(self, request, view):

        # Already attached by a previous permission check — just validate
        if hasattr(request, "tenant_user") and request.tenant_user:
            return request.tenant_user.is_active

        if not request.user or not request.user.is_authenticated:
            logger.error("HasTenantProfile: user not authenticated")
            return False

        try:
            # ✅ OneToOneField reverse accessor — no filter needed
            tenant_user = request.user.tenant_profile

            if not tenant_user.is_active:
                logger.error(
                    f"HasTenantProfile: TenantUser inactive for {request.user.email}"
                )
                return False

            request.tenant_user = tenant_user
            logger.info(
                f"HasTenantProfile: attached {tenant_user.staff_id} (role={tenant_user.role})"
            )
            return True

        except Exception:
            # tenant_profile doesn't exist — user has no TenantUser in this schema
            logger.error(
                f"HasTenantProfile: no TenantUser for {request.user.email} "
                f"in schema {request.user.__class__._default_manager.db}"
            )
            return False

class IsStaff(BasePermission):
    """Any tenant role except "member" and "agent" — for organisation-wide
    data (all clients' loans, dashboard totals). Members only ever see their
    own data, through the /portal/* endpoints; field agents only reach what
    their per-module permissions grant (can()), scoped to their recruits."""
    def has_permission(self, request, view):
        tenant_user = getattr(request.user, "tenant_profile", None)
        return tenant_user is not None and tenant_user.role not in ("member", "agent")
