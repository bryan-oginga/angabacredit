"""
Group lending API (plan feature "group_lending", permission module "groups").

  GET/POST   /api/v1/groups/                                   groups (with totals) / create
  GET/PATCH  /api/v1/groups/<id>/                              group, member rows, totals / edit
  POST       /api/v1/groups/<id>/members/                      {member_id, role?}
  PATCH/DEL  /api/v1/groups/<id>/members/<membership_id>/      {role} / leave the group
  GET/POST   /api/v1/groups/<id>/collection/?date=             meeting sheet / {date, method, reference, rows}
  GET        /api/v1/groups/savings/<member_id>/               balance + history
  POST       /api/v1/groups/savings/<member_id>/deposit/       {amount, method, reference, date, notes}
  POST       /api/v1/groups/savings/<member_id>/refund/        same body
  POST       /api/v1/groups/savings/<member_id>/apply/         {loan_id, amount, notes}
  GET        /api/v1/groups/eligibility/<member_id>/           group, savings and loan cap for the loan form
  GET/PATCH  /api/v1/groups/settings/                          the organisation's switch and rules (edit: admins)
  GET        /api/v1/groups/staff-options/                     staff who can run a group (officer picker)
"""
import datetime
from decimal import Decimal

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from group_lending import services
from group_lending.models import (
    GroupLendingSettings, GroupMembership, GroupSavingsTransaction, LendingGroup,
)
from lendpoint.common.permissions.base import HasTenantProfile, requires_feature
from lendpoint.common.scoping import scope_request
from tenant_accounts.permissions.base import can

class GroupLendingOn(BasePermission):
    message = "Group lending is switched off. An administrator can switch it on under Organization Settings."

    def has_permission(self, request, view):
        return services.feature_on()


BASE = [IsAuthenticated, HasTenantProfile, GroupLendingOn]


def _me(request):
    return request.user.tenant_profile


def _name(request):
    return _me(request).full_name


def _groups(request):
    return scope_request(LendingGroup.objects.select_related("loan_officer", "branch"), request,
                         branch_lookup="branch", officer_lookup="loan_officer")


def _group(request, pk):
    return get_object_or_404(_groups(request), pk=pk)


def _member(pk):
    from members.models import Member
    return get_object_or_404(Member.objects.select_related("tenant_user"), pk=pk)


def _date(value, field="date"):
    if not value:
        return timezone.localdate()
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({field: "Use YYYY-MM-DD."})


def _fail(exc):
    raise ValidationError({"detail": str(exc)})


class GroupSerializer(serializers.ModelSerializer):
    loan_officer_name = serializers.CharField(source="loan_officer.full_name", read_only=True, default=None)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = LendingGroup
        fields = ["id", "name", "registration_number", "meeting_day", "meeting_frequency", "meeting_place",
                  "loan_officer", "loan_officer_name", "branch", "branch_name", "status", "notes",
                  "created_by", "created_at"]
        read_only_fields = ["created_by", "created_at"]

    def validate_loan_officer(self, value):
        if value is not None and value.role in ("member", "investor"):
            raise serializers.ValidationError("Pick a staff member.")
        return value


def _with_totals(groups):
    """Members, savings, outstanding and arrears per group, in a few queries."""
    groups = list(groups)
    memberships = GroupMembership.objects.filter(group__in=groups, is_active=True).values_list("group_id", "member_id")
    by_group = {}
    for gid, mid in memberships:
        by_group.setdefault(gid, []).append(mid)
    ids = [mid for mids in by_group.values() for mid in mids]
    saved = services.savings_balances(ids)
    outstanding = services._outstanding(ids)
    overdue = services.amounts_due(ids, timezone.localdate(), overdue_only=True)
    out = []
    for g in groups:
        mids = by_group.get(g.pk, [])
        total = lambda d: str(sum((d.get(m, services.ZERO) for m in mids), services.ZERO))
        out.append({**GroupSerializer(g).data, "members": len(mids), "savings": total(saved),
                    "outstanding": total(outstanding), "overdue": total(overdue),
                    "members_behind": sum(1 for m in mids if overdue.get(m))})
    return out


class GroupListCreateView(APIView):
    permission_classes = BASE + [can("groups", GET="view", POST="add")]

    def get(self, request):
        qs = _groups(request)
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("search"):
            qs = qs.filter(Q(name__icontains=request.query_params["search"])
                           | Q(registration_number__icontains=request.query_params["search"]))
        return Response(_with_totals(qs))

    def post(self, request):
        s = GroupSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        me = _me(request)
        group = s.save(created_by=me.full_name, branch=s.validated_data.get("branch") or me.branch,
                       loan_officer=s.validated_data.get("loan_officer") or (me if me.role == "loan_officer" else None))
        return Response(_with_totals([group])[0], status=201)


class GroupStaffOptionsView(APIView):
    """
    GET /api/v1/groups/staff-options/ — who can run a group (the "Loan officer"
    picker): every active staff member, not only the loan_officer role, matching
    GroupSerializer.validate_loan_officer. Branch-level staff see their branch.
    Not tied to the officer_assignment plan feature, which gates loan assignment.
    """
    permission_classes = BASE + [can("groups", GET="view")]

    def get(self, request):
        from lendpoint.common.scoping import scope_to_branch
        from tenant_accounts.models.tenant_user import TenantUser

        qs = (TenantUser.objects.filter(is_active=True).exclude(role__in=("member", "investor"))
              .select_related("branch").order_by("first_name", "last_name"))
        qs = scope_to_branch(qs, _me(request), branch_lookup="branch", officer_lookup=None)
        return Response([
            {"id": u.id, "name": u.full_name, "role": u.get_role_display(),
             "branch_name": u.branch.name if u.branch_id else None}
            for u in qs
        ])


class GroupDetailView(APIView):
    permission_classes = BASE + [can("groups", GET="view", PATCH="change")]

    def get(self, request, pk):
        group = _group(request, pk)
        rows = services.member_rows(group)
        return Response({**GroupSerializer(group).data, "members": rows, "totals": services.totals(rows),
                         "rules": _rules(GroupLendingSettings.get())})

    def patch(self, request, pk):
        group = _group(request, pk)
        s = GroupSerializer(group, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return self.get(request, pk)


class GroupMembersView(APIView):
    permission_classes = BASE + [can("groups", "add")]

    def post(self, request, pk):
        group = _group(request, pk)
        role = request.data.get("role") or GroupMembership.Role.MEMBER
        if role not in GroupMembership.Role.values:
            raise ValidationError({"role": "Unknown role."})
        try:
            services.add_member(group, _member(request.data.get("member_id")), role)
        except services.GroupLendingError as exc:
            _fail(exc)
        return Response({"members": services.member_rows(group)}, status=201)


class GroupMembershipView(APIView):
    permission_classes = BASE + [can("groups", "change")]

    def _membership(self, request, pk, membership_id):
        group = _group(request, pk)
        return group, get_object_or_404(GroupMembership, pk=membership_id, group=group, is_active=True)

    def patch(self, request, pk, membership_id):
        group, membership = self._membership(request, pk, membership_id)
        role = request.data.get("role")
        if role not in GroupMembership.Role.values:
            raise ValidationError({"role": "Unknown role."})
        membership.role = role
        membership.save(update_fields=["role"])
        return Response({"members": services.member_rows(group)})

    def delete(self, request, pk, membership_id):
        group, membership = self._membership(request, pk, membership_id)
        try:
            services.remove_member(membership)
        except services.GroupLendingError as exc:
            _fail(exc)
        return Response({"members": services.member_rows(group)})


class GroupCollectionView(APIView):
    permission_classes = BASE + [can("groups", GET="view", POST="collect")]

    def get(self, request, pk):
        group = _group(request, pk)
        on = _date(request.query_params.get("date"))
        rows = services.member_rows(group, on)
        return Response({"group": GroupSerializer(group).data, "date": on, "rows": rows,
                         "totals": services.totals(rows)})

    def post(self, request, pk):
        group = _group(request, pk)
        rows = request.data.get("rows")
        if not isinstance(rows, list) or not rows:
            raise ValidationError({"rows": "Enter at least one member's amounts."})
        method = request.data.get("method") or "cash"
        if method not in GroupSavingsTransaction.Method.values:
            raise ValidationError({"method": "cash, mpesa or bank."})
        try:
            result = services.record_collection(
                group, rows, date=_date(request.data.get("date")), method=method,
                reference=(request.data.get("reference") or "").strip(), recorded_by=_name(request),
            )
        except (services.GroupLendingError, ArithmeticError, ValueError) as exc:
            _fail(exc)
        return Response(result, status=201)


def _txn(t):
    return {"id": t.id, "kind": t.kind, "kind_label": t.get_kind_display(), "amount": str(t.amount),
            "method": t.method, "reference": t.reference, "date": t.date, "notes": t.notes,
            "loan_ref": t.loan.application_ref if t.loan_id else None, "group": t.group.name if t.group_id else None,
            "recorded_by": t.recorded_by}


class MemberSavingsView(APIView):
    permission_classes = BASE + [can("groups", "view")]

    def get(self, request, member_id):
        member = _member(member_id)
        membership = services.active_membership(member)
        history = GroupSavingsTransaction.objects.filter(member=member).select_related("loan", "group")[:200]
        return Response({"member_id": member.pk, "name": member.full_name,
                         "group": {"id": membership.group_id, "name": membership.group.name} if membership else None,
                         "balance": str(services.savings_balance(member)),
                         "transactions": [_txn(t) for t in history]})


class SavingsMovementView(APIView):
    """deposit (collect) · refund / apply (withdraw)."""
    action = None

    def get_permissions(self):
        perm = "collect" if self.action == "deposit" else "withdraw"
        return [p() for p in BASE + [can("groups", perm)]]

    def post(self, request, member_id):
        member = _member(member_id)
        data = request.data
        try:
            if self.action == "apply":
                from loans.models.loan_application import LoanApplication
                loan = get_object_or_404(LoanApplication, pk=data.get("loan_id"), applicant=member)
                txn = services.apply_to_loan(member, loan, data.get("amount"), notes=data.get("notes") or "",
                                             recorded_by=_name(request))
            else:
                method = data.get("method") or "cash"
                if method not in GroupSavingsTransaction.Method.values:
                    raise ValidationError({"method": "cash, mpesa or bank."})
                fn = services.deposit if self.action == "deposit" else services.refund
                txn = fn(member, data.get("amount"), method=method, reference=(data.get("reference") or "").strip(),
                         date=_date(data.get("date")), notes=data.get("notes") or "", recorded_by=_name(request))
        except (services.GroupLendingError, ArithmeticError) as exc:
            _fail(exc)
        return Response({"transaction": _txn(txn), "balance": str(services.savings_balance(member))}, status=201)


class EligibilityView(APIView):
    # The loan form asks while an officer creates a loan.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "add")]

    def get(self, request, member_id):
        return Response(services.eligibility(_member(member_id)))


def _rules(rules):
    return {"enabled": rules.enabled,
            "savings_multiplier": str(rules.savings_multiplier.normalize()), "min_group_size": rules.min_group_size,
            "block_when_group_in_arrears": rules.block_when_group_in_arrears,
            "group_guarantees": rules.group_guarantees}


class GroupSettingsView(APIView):
    # Plan only (not the organisation's switch): this is where the switch lives.
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("group_lending"), can("groups", "view")]

    def get(self, request):
        return Response(_rules(GroupLendingSettings.get()))

    def patch(self, request):
        if _me(request).role != "business_admin":
            raise PermissionDenied("Only an administrator can change the group lending rules.")
        rules = GroupLendingSettings.get()
        data = request.data
        if "savings_multiplier" in data:
            try:
                value = Decimal(str(data["savings_multiplier"]))
            except ArithmeticError:
                raise ValidationError({"savings_multiplier": "Enter a number."})
            if value < 0 or value > 100:
                raise ValidationError({"savings_multiplier": "Between 0 and 100."})
            rules.savings_multiplier = value
        if "min_group_size" in data:
            try:
                size = int(data["min_group_size"])
            except (TypeError, ValueError):
                raise ValidationError({"min_group_size": "Enter a whole number."})
            if size < 1 or size > 100:
                raise ValidationError({"min_group_size": "Between 1 and 100."})
            rules.min_group_size = size
        for flag in ("enabled", "block_when_group_in_arrears", "group_guarantees"):
            if flag in data:
                setattr(rules, flag, bool(data[flag]))
        rules.save()
        return Response(_rules(rules))
