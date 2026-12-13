"""
Branch/officer-scoping for staff queries.

Each restriction is gated by the plan feature that governs it, NOT
applied unconditionally by role — a tenant on a plan without that
feature never has the data the restriction depends on (no Branch rows
without 'multi_branch'; no assigned_officer values without
'officer_assignment'), so applying it unconditionally would silently
zero out that role's results instead of leaving them unrestricted.

- business_admin: always unrestricted (sees everything).
- branch_manager: restricted to their own branch, but ONLY if
  'multi_branch' is enabled for the tenant. Off that plan, there are no
  Branch rows to scope by, so branch_manager is left unrestricted.
- loan_officer: branch-restricted under the same 'multi_branch' rule as
  branch_manager, AND restricted to applications assigned to them
  (or unassigned ones whose client they manage: officer_q), but
  ONLY if 'officer_assignment' is enabled. Off that plan, no loan ever
  has assigned_officer set, so filtering by it would zero out every
  loan_officer's results — left unrestricted instead.
- agent (field agent): limited to the clients they registered themselves
  wherever the query names an `agent_lookup` (the path to
  Member.registered_by). Queries without one — e.g. loans, if an admin
  grants an agent loan access — are branch-scoped like branch_manager.
- any other role (auditor, investor, member) or no tenant profile: left
  unrestricted by this function — scoped by their own permission classes
  elsewhere, not by branch.

Used both as a mixin for class-based views (`BranchScopedQuerysetMixin`)
and directly by report services, which are plain staticmethods with no
`self.request` to hang a mixin off of.
"""

BRANCH_SCOPED_ROLES = ("branch_manager", "loan_officer", "agent")


def branch_q(lookup, branch_id):
    """
    Q matching records in branch `branch_id` via `lookup` (e.g. "branch",
    "loan_application__branch", "tenant_user__branch_id").

    The Main Branch also owns records that have no branch at all — clients,
    loans and expenses created before the organisation used branches — so
    viewing Main includes them, without rewriting any existing data.
    """
    from django.db.models import Q
    from branch.models import Branch
    from branch.utils import MAIN_BRANCH_CODE

    q = Q(**{lookup: branch_id})
    if Branch.objects.filter(pk=branch_id, code=MAIN_BRANCH_CODE).exists():
        q |= Q(**{f"{lookup}__isnull": True})
    return q


def active_branch_id(request):
    """The branch an admin is currently viewing (navbar switcher → ?branch_id=), or None."""
    value = request.query_params.get("branch_id") if hasattr(request, "query_params") else None
    return int(value) if value and str(value).isdigit() else None


def scope_to_branch(qs, tenant_user, branch_lookup="branch", officer_lookup="assigned_officer",
                    agent_lookup=None):
    if tenant_user is None or tenant_user.role not in BRANCH_SCOPED_ROLES:
        return qs

    if tenant_user.role == "agent" and agent_lookup:
        # Their own recruits — tighter than any branch rule, so it replaces
        # it (a recruit later moved to another branch stays visible). Not
        # plan-gated: registered_by is always recorded.
        return qs.filter(**{agent_lookup: tenant_user})

    from settings.models.tenant_features import TenantFeatures
    tf = TenantFeatures.for_tenant()

    if tf.is_enabled("multi_branch"):
        if not tenant_user.branch_id:
            # multi_branch IS in use for this tenant, but this staffer
            # has no branch assigned — fail closed, that's a real gap to
            # fix (assign them a branch), not "branches don't apply here".
            return qs.none()
        qs = qs.filter(branch_q(branch_lookup, tenant_user.branch_id))

    if (
        tenant_user.role == "loan_officer"
        and officer_lookup
        and tf.is_enabled("officer_assignment")
        and not officers_see_branch_loans()
    ):
        qs = qs.filter(officer_q(officer_lookup, tenant_user))

    return qs


def officer_q(lookup, tenant_user):
    """
    Q for the loans a loan officer handles: those assigned to them, plus loans nobody is
    assigned to whose client they manage (Member.account_manager). Migrated loans come in
    with no officer, so without the second part an officer who manages every migrated
    client would see an empty loan list.
    """
    from django.db.models import Q
    q = Q(**{lookup: tenant_user})
    if lookup.endswith("assigned_officer"):
        loan = lookup[:-len("assigned_officer")]
        q |= Q(**{f"{lookup}__isnull": True, f"{loan}applicant__account_manager": tenant_user})
    return q


def officers_see_branch_loans() -> bool:
    """Organisation setting (Settings → Clients & loans): loan officers see every loan in
    their branch instead of only the loans assigned to them. Off by default."""
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("loan_officers_see_branch_loans").first()
    return bool(gov and gov.loan_officers_see_branch_loans)


def scope_request(qs, request, branch_lookup="branch", officer_lookup="assigned_officer"):
    """
    scope_to_branch() for the requesting staffer, plus the admin branch
    switcher's ?branch_id= filter (injected on every request by apiClient.js).
    For APIViews/report helpers that build their own querysets — generic
    views should use BranchScopedQuerysetMixin instead.

    branch_lookup/officer_lookup are the paths from qs's model to Branch /
    the assigned officer, e.g. "loan_application__branch" for GeneralLedger.
    """
    tenant_user = getattr(request.user, "tenant_profile", None)
    qs = scope_to_branch(qs, tenant_user, branch_lookup, officer_lookup)

    branch_id = active_branch_id(request)
    if branch_id:
        qs = qs.filter(branch_q(branch_lookup, branch_id))
    return qs


def scope_members(qs, tenant_user, prefix=""):
    """
    Account managers: when the organisation turns on officers_see_own_clients_only, a
    loan officer sees only the clients they manage (Member.account_manager), plus
    clients they registered that nobody manages yet. Off (the default), nothing
    changes. `prefix` is the path from qs's model to Member ("" for Member itself).
    """
    if tenant_user is None or tenant_user.role != "loan_officer":
        return qs
    from django.db.models import Q
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.first()
    if not (gov and gov.officers_see_own_clients_only):
        return qs
    return qs.filter(Q(**{f"{prefix}account_manager": tenant_user})
                     | Q(**{f"{prefix}account_manager__isnull": True, f"{prefix}registered_by": tenant_user}))


MEMBER_LOOKUPS = {"branch_lookup": "tenant_user__branch", "officer_lookup": None, "agent_lookup": "registered_by"}


def scoped_members(qs, tenant_user):
    """Member queryset as the client list shows it to this staffer: branch,
    field-agent recruits, and the account-manager rule."""
    return scope_members(scope_to_branch(qs, tenant_user, **MEMBER_LOOKUPS), tenant_user)


def member_in_scope(tenant_user, member) -> bool:
    """Single-client check for views that fetch a client by id themselves."""
    from members.models import Member
    if tenant_user is None:
        return False
    if tenant_user.role not in BRANCH_SCOPED_ROLES:
        return True
    return scoped_members(Member.objects.filter(pk=member.pk), tenant_user).exists()


def loan_in_scope(request, view, loan) -> bool:
    """Single-loan check — the same rule as the loan detail page (CanViewLoan)."""
    from loans.api.permissions.loan_permissions import CanViewLoan
    return CanViewLoan().has_object_permission(request, view, loan)


# Lookups for the models most report/finance views query.
GL_LOOKUPS = {"branch_lookup": "loan_application__branch", "officer_lookup": "loan_application__assigned_officer"}
SCHEDULE_LOOKUPS = {"branch_lookup": "loan__branch", "officer_lookup": "loan__assigned_officer"}
EXPENSE_LOOKUPS = {"branch_lookup": "branch", "officer_lookup": None}


class BranchScopedQuerysetMixin:
    """
    Mixin for DRF generic views. Call self.scope_to_branch(qs) inside
    get_queryset() after applying your own base filters.

    Override branch_lookup/officer_lookup on the view if the model's
    fields aren't named "branch"/"assigned_officer" — e.g. Member has no
    denormalized branch field, so MemberListView sets
    branch_lookup = "tenant_user__branch" and officer_lookup = None.
    """

    branch_lookup = "branch"
    officer_lookup = "assigned_officer"
    agent_lookup = None
    members_scoped = False      # client (Member) querysets: also apply the account-manager rule

    def scope_to_branch(self, qs):
        tenant_user = getattr(self.request.user, "tenant_profile", None)
        qs = scope_to_branch(qs, tenant_user, self.branch_lookup, self.officer_lookup, self.agent_lookup)
        if self.members_scoped:
            qs = scope_members(qs, tenant_user)
        return qs
