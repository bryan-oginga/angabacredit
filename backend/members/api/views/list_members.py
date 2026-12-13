from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from lendpoint.common.scoping import branch_q
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from members.api.serializers.member_list_serializer import MemberListSerializer
from rest_framework import generics
from rest_framework.response import Response
from members.models import Member
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from tenant_accounts.permissions.members import CanViewMembers


class MemberListView(BranchScopedQuerysetMixin, generics.ListAPIView):
    serializer_class = MemberListSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewMembers]

    # Member has no denormalized branch field — it proxies to
    # tenant_user.branch (see members/models/member.py), so the scoping
    # lookup has to traverse the relation. Officers don't "own" members
    # the way they own loan applications, so officer scoping is skipped.
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    members_scoped = True
    agent_lookup = "registered_by"   # field agents see only their own recruits

    filter_backends = [SearchFilter, OrderingFilter, DjangoFilterBackend]

    search_fields = [
        'tenant_user__first_name',
        'tenant_user__last_name',
        'tenant_user__email',
        'tenant_user__phone_number',
        'membership_number',
    ]

    ordering_fields = ['id', 'created_at']
    ordering = ['-created_at']

    filterset_fields = ['is_activated', 'is_kyc_verified', 'registration_source', 'registered_by']

    def get_queryset(self):
        qs = Member.objects.select_related('tenant_user', 'registered_by', 'account_manager').all()

        tenant_user = getattr(self.request.user, "tenant_profile", None)
        if tenant_user is not None and tenant_user.role == "member":
            # role_policy.ROLE_POLICY["member"] is view-own-profile only —
            # CanViewMembers (allowed_apps/allowed_actions) can't express
            # "only yourself", so it's enforced here at the queryset level.
            return qs.filter(tenant_user=tenant_user)

        qs = self.scope_to_branch(qs)

        branch_id = self.request.query_params.get('branch_id')
        if branch_id:
            qs = qs.filter(branch_q("tenant_user__branch_id", branch_id)) if str(branch_id).isdigit() else qs

        # ?position=running|defaulted|closed (migrated clients) · ?account_manager=<staff id>|none
        position = self.request.query_params.get('position')
        if position in Member.LegacyPosition.values:
            qs = qs.filter(legacy_position=position)
        manager = self.request.query_params.get('account_manager')
        if manager == 'none':
            qs = qs.filter(account_manager__isnull=True)
        elif manager and manager.isdigit():
            qs = qs.filter(account_manager_id=int(manager))

        # ?reactivated=month — the dashboard's Reactivated card.
        if self.request.query_params.get('reactivated') == 'month':
            from analytics.services.dashboard_cards import reactivated_this_month
            qs = qs.filter(pk__in=reactivated_this_month())

        return qs


class MemberStatsView(BranchScopedQuerysetMixin, generics.GenericAPIView):
    """
    Aggregate member counts (total/active/kyc/pending) computed over the full
    scoped queryset — independent of MemberListView's pagination, so stat
    tiles never get capped at a single page's worth of results.
    """
    serializer_class = MemberListSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewMembers]

    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    members_scoped = True
    agent_lookup = "registered_by"

    def get_queryset(self):
        qs = Member.objects.all()

        tenant_user = getattr(self.request.user, "tenant_profile", None)
        if tenant_user is not None and tenant_user.role == "member":
            return qs.filter(tenant_user=tenant_user)

        qs = self.scope_to_branch(qs)

        branch_id = self.request.query_params.get('branch_id')
        if branch_id:
            qs = qs.filter(branch_q("tenant_user__branch_id", branch_id)) if str(branch_id).isdigit() else qs

        return qs

    def get(self, request, *args, **kwargs):
        qs = self.get_queryset()
        return Response({
            "total": qs.count(),
            "active": qs.filter(is_activated=True).count(),
            "kyc_verified": qs.filter(is_kyc_verified=True).count(),
            "pending_activation": qs.filter(is_activated=False, is_kyc_verified=True).count(),
        })

class MemberExportView(MemberListView):
    """
    GET /api/v1/members/export/?type=xlsx|pdf  (+ the same search/filters as the list)

    Every client the list would show — all pages, not just the one on screen.
    ?type= rather than ?format=, which DRF reserves.
    """
    pagination_class = None

    def get(self, request, *args, **kwargs):
        from lendpoint.common.table_export import currency_symbol, file_response
        from members.services.export import build_pdf, build_xlsx

        members = (self.filter_queryset(self.get_queryset())
                   .select_related("tenant_user__branch", "account_manager"))
        p = request.query_params
        notes = []
        if p.get("is_activated") in ("true", "false"):
            notes.append("Active" if p["is_activated"] == "true" else "Inactive")
        if p.get("is_kyc_verified") in ("true", "false"):
            notes.append("KYC verified" if p["is_kyc_verified"] == "true" else "KYC pending")
        if p.get("registration_source"):
            notes.append(f"Source: {p['registration_source'].replace('_', ' ')}")
        if p.get("search"):
            notes.append(f'Search: "{p["search"]}"')
        note = "Filters: " + " · ".join(notes) if notes else ""

        fmt = "pdf" if p.get("type") == "pdf" else "xlsx"
        content = (build_pdf(members, currency_symbol(), filters_note=note) if fmt == "pdf"
                   else build_xlsx(members, currency_symbol()))
        try:
            from tenantaudit.activity import log_event
            log_event("member", "export", f"Exported {members.count()} clients ({fmt})")
        except Exception:
            pass
        return file_response(content, fmt, "clients")
