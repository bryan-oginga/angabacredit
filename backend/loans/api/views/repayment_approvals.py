# loans/api/views/repayment_approvals.py
"""
  GET  /api/v1/loans/repayment-approvals/?status=pending&loan=<id>
  POST /api/v1/loans/repayment-approvals/<pk>/approve/   {note?}
  POST /api/v1/loans/repayment-approvals/<pk>/reject/    {reason}

Approvers (loans.verify_repayment) see every held repayment they could see
the loan of; staff who only record repayments see their own submissions.
"""
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.models.pending_repayment import PendingRepayment
from loans.services.manual_repayment_service import RepaymentNotAllowed
from loans.services.repayment_approval import ApprovalError, verify_repayment, reject_repayment
from settings.models.tenant_features import TenantFeatures
from tenant_accounts.permissions.base import can


class PendingRepaymentSerializer(serializers.ModelSerializer):
    loan_ref     = serializers.CharField(source="loan.application_ref", read_only=True)
    client_name  = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    outstanding_balance = serializers.DecimalField(source="loan.outstanding_balance", max_digits=14,
                                                   decimal_places=2, read_only=True)

    class Meta:
        model = PendingRepayment
        fields = [
            "id", "loan", "loan_ref", "client_name", "outstanding_balance",
            "amount", "payment_date", "payment_method", "reference", "notes",
            "status", "status_label", "submitted_by_label", "submitted_at",
            "reviewed_by_label", "reviewed_at", "review_note",
        ]

    def get_client_name(self, obj):
        member = obj.loan.applicant
        tu = getattr(member, "tenant_user", None)
        name = " ".join(filter(None, [getattr(tu, "first_name", ""), getattr(tu, "last_name", "")]))
        return name or str(member)


def _scoped(qs, tenant_user):
    if tenant_user.role == "business_admin":
        return qs
    if not tenant_user.has_module_perm("loans", "verify_repayment"):
        return qs.filter(submitted_by=tenant_user)
    if TenantFeatures.for_tenant().is_enabled("multi_branch") and tenant_user.branch_id:
        return qs.filter(loan__branch_id=tenant_user.branch_id)
    return qs


class PendingRepaymentListView(ListAPIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", ("verify_repayment", "repay"))]
    serializer_class = PendingRepaymentSerializer

    def get_queryset(self):
        qs = PendingRepayment.objects.select_related("loan__applicant__tenant_user")
        wanted = self.request.query_params.get("status", "pending")
        if wanted in PendingRepayment.Status.values:
            qs = qs.filter(status=wanted)
        loan = self.request.query_params.get("loan")
        if loan and loan.isdigit():
            qs = qs.filter(loan_id=int(loan))
        return _scoped(qs, self.request.user.tenant_profile)


class _ReviewView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "verify_repayment")]

    def _check_scope(self, request, pk):
        tenant_user = request.user.tenant_profile
        return _scoped(PendingRepayment.objects.filter(pk=pk), tenant_user).exists()

    def _label(self, request):
        return getattr(request.user, "email", None) or str(request.user)


class ApprovePendingRepaymentView(_ReviewView):
    def post(self, request, pk):
        if not self._check_scope(request, pk):
            return Response({"detail": "Repayment not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            pending, loan = verify_repayment(
                pk, tenant_user=request.user.tenant_profile, label=self._label(request),
                note=request.data.get("note", ""),
            )
        except (ApprovalError, RepaymentNotAllowed) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            **PendingRepaymentSerializer(pending).data,
            "loan_status": loan.loan_status,
            "outstanding_balance": str(loan.outstanding_balance),
        })


class RejectPendingRepaymentView(_ReviewView):
    def post(self, request, pk):
        if not self._check_scope(request, pk):
            return Response({"detail": "Repayment not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            pending = reject_repayment(
                pk, reason=request.data.get("reason", ""),
                tenant_user=request.user.tenant_profile, label=self._label(request),
            )
        except ApprovalError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(PendingRepaymentSerializer(pending).data)


# ── Other actions under maker-checker (loans.models.ActionApproval) ───────────
#   GET  /api/v1/loans/action-approvals/?status=pending&loan=<id>&member=<id>&kind=<kind>
#   POST /api/v1/loans/action-approvals/<pk>/approve/   {note?}
#   POST /api/v1/loans/action-approvals/<pk>/reject/    {reason}

from loans.models.action_approval import ActionApproval  # noqa: E402
from loans.services import action_approval as actions  # noqa: E402


class ActionApprovalSerializer(serializers.ModelSerializer):
    kind_label   = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    loan_ref     = serializers.CharField(source="loan.application_ref", read_only=True, default=None)
    client_name  = serializers.SerializerMethodField()

    class Meta:
        model = ActionApproval
        fields = [
            "id", "kind", "kind_label", "status", "status_label", "loan", "loan_ref", "member", "client_name",
            "summary", "amount", "payload", "submitted_by_label", "submitted_at",
            "reviewed_by_label", "reviewed_at", "review_note", "result",
        ]

    def get_client_name(self, obj):
        member = obj.member or (obj.loan.applicant if obj.loan_id else None)
        if member is None:
            return ""
        tu = getattr(member, "tenant_user", None)
        name = " ".join(filter(None, [getattr(tu, "first_name", ""), getattr(tu, "last_name", "")]))
        return name or str(member)


def _scoped_actions(qs, tenant_user):
    if tenant_user.role == "business_admin":
        return qs
    if not tenant_user.has_module_perm(*actions.VERIFY):
        return qs.filter(submitted_by=tenant_user)
    if TenantFeatures.for_tenant().is_enabled("multi_branch") and tenant_user.branch_id:
        from django.db.models import Q
        return qs.filter(Q(loan__branch_id=tenant_user.branch_id) | Q(loan__isnull=True, member__tenant_user__branch_id=tenant_user.branch_id))
    return qs


class ActionApprovalListView(ListAPIView):
    # Approvers see the queue; anyone else sees what they submitted.
    permission_classes = [IsAuthenticated, HasTenantProfile]
    serializer_class = ActionApprovalSerializer

    def get_queryset(self):
        tenant_user = self.request.user.tenant_profile
        if tenant_user.role == "member":
            return ActionApproval.objects.none()
        qs = ActionApproval.objects.select_related("loan__applicant__tenant_user", "member__tenant_user")
        p = self.request.query_params
        if p.get("status", "pending") in ActionApproval.Status.values:
            qs = qs.filter(status=p.get("status", "pending"))
        if p.get("kind") in ActionApproval.Kind.values:
            qs = qs.filter(kind=p["kind"])
        if (p.get("loan") or "").isdigit():
            qs = qs.filter(loan_id=int(p["loan"]))
        if (p.get("member") or "").isdigit():
            qs = qs.filter(member_id=int(p["member"]))
        return _scoped_actions(qs, tenant_user)


class _ActionReviewView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "verify_actions")]

    def _in_scope(self, request, pk):
        return _scoped_actions(ActionApproval.objects.filter(pk=pk), request.user.tenant_profile).exists()


class ApproveActionView(_ActionReviewView):
    def post(self, request, pk):
        if not self._in_scope(request, pk):
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            approval = actions.approve(pk, tenant_user=request.user.tenant_profile, note=request.data.get("note", ""))
        except actions.ApprovalError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ActionApprovalSerializer(approval).data)


class RejectActionView(_ActionReviewView):
    def post(self, request, pk):
        if not self._in_scope(request, pk):
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            approval = actions.reject(pk, tenant_user=request.user.tenant_profile, reason=request.data.get("reason", ""))
        except actions.ApprovalError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ActionApprovalSerializer(approval).data)


class ApprovalCountsView(APIView):
    """GET — how many repayments and other actions are waiting, for the nav badge and the app."""
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        tu = request.user.tenant_profile
        repayments = actions_count = 0
        if tu.has_module_perm("loans", "verify_repayment"):
            repayments = _scoped(PendingRepayment.objects.filter(status=PendingRepayment.Status.PENDING), tu).count()
        if tu.has_module_perm(*actions.VERIFY):
            actions_count = _scoped_actions(ActionApproval.objects.filter(status=ActionApproval.Status.PENDING), tu).count()
        return Response({"repayments": repayments, "actions": actions_count, "total": repayments + actions_count})
