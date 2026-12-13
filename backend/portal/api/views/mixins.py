from rest_framework.response import Response
from members.models.member import Member


class MemberResolveMixin:
    """
    Shared mixin for all portal views that need to resolve request.user
    to a Member instance via the OneToOne TenantUser → Member chain.
    """

    def resolve_member(self, request):
        try:
            # ✅ OneToOne reverse accessor — replaces tenant_profiles.filter()
            tenant_user = request.user.tenant_profile
        except Exception:
            return None, Response({"detail": "Tenant profile not found."}, status=404)

        if tenant_user.role != "member":
            return None, Response({"detail": "Access restricted to members."}, status=403)

        try:
            return tenant_user.member_profile, None
        except Member.DoesNotExist:
            return None, Response({"detail": "Client profile not found."}, status=404)