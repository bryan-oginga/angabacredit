from rest_framework import status
from rest_framework.generics import RetrieveUpdateDestroyAPIView
from rest_framework.response import Response
from members.models import Member
from loans.models.loan_application import LoanApplication
from members.api.serializers.update_member_serializer import UpdateMemberSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from tenant_accounts.permissions.members import CanViewMembers, CanEditMember, CanDeleteMember
import logging
from django.db import transaction, IntegrityError

logger = logging.getLogger(__name__)


class UpdateMemberView(BranchScopedQuerysetMixin, RetrieveUpdateDestroyAPIView):
    queryset = Member.objects.all()
    serializer_class = UpdateMemberSerializer
    lookup_field = 'id'

    # Same scope as the client list: branch staff see their branch, a field
    # agent only the clients they registered.
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    members_scoped = True
    agent_lookup = "registered_by"

    def get_throttles(self):
        # Tighter staff_write tier only for the write paths (PUT/PATCH/DELETE)
        # — plain GET/retrieve stays on the generic "user" rate, since it's
        # normal for staff to look up member profiles often during the day
        # and that's not the bulk-write risk SECURITY_AUDIT.md #9 is about.
        self.throttle_scope = "staff_write" if self.request.method in ("PUT", "PATCH", "DELETE") else None
        return super().get_throttles()

    def get_permissions(self):
        base = [IsAuthenticated(), HasTenantProfile()]
        if self.request.method in ("PUT", "PATCH"):
            base.append(CanEditMember())
        elif self.request.method == "DELETE":
            base.append(CanDeleteMember())
        else:
            base.append(CanViewMembers())
        return base

    def get_queryset(self):
        return self.scope_to_branch(Member.objects.all())

    def update(self, request, *args, **kwargs):
        logger.info(f"📥 Update request for Member ID = {kwargs.get('id')}")
        logger.debug(f"📦 request.data keys: {list(request.data.keys())}")
        logger.debug(f"📦 is_kyc_verified raw: {repr(request.data.get('is_kyc_verified'))}")

        instance = self.get_object()
        partial = request.method.lower() == 'patch'
        serializer = self.get_serializer(instance, data=request.data, partial=partial)

        try:
            serializer.is_valid(raise_exception=True)
            held_note = _hold_limit_change(request, instance, serializer.validated_data)
            # serializer.update() already handles:
            #   - Member scalar fields (including is_kyc_verified)
            #   - TenantUser fields (email, phone) via source="tenant_user.*"
            #   - Access channels upsert
            # Do NOT manually re-save tenant_user here — the serializer does it.
            serializer.save()

            logger.info(f"✅ Member {instance.id} updated — is_kyc_verified={instance.is_kyc_verified}")

            return Response(
                {
                    "success": True,
                    "message": "Client updated successfully" + (f". {held_note}" if held_note else ""),
                    "pending_approval": bool(held_note),
                    "data": serializer.data,   # serializer.data re-reads from DB via to_representation
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.exception(f"❌ Error updating Member: {str(e)}")
            return Response(
                {"success": False, "error": str(e), "details": getattr(e, 'detail', None)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def destroy(self, request, *args, **kwargs):
        logger.info(f"🗑 Delete request for Member ID = {kwargs.get('id')}")

        try:
            instance = self.get_object()
            tenant_user = instance.tenant_user

            if tenant_user is None:
                return Response(
                    {"success": False, "error": "Client has no linked user profile"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            active_loans = instance.loans.filter(
                loan_status__in=LoanApplication.ACTIVE_STATUSES
            ).count()
            if active_loans > 0:
                return Response(
                    {
                        "success": False,
                        "error": f"This client has {active_loans} active loan(s) and cannot be removed. "
                                 f"Close or settle their loans first.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            outstanding_wallet_balance = instance.wallet_accounts.filter(
                balance__gt=0
            ).count()
            if outstanding_wallet_balance > 0:
                return Response(
                    {
                        "success": False,
                        "error": "This client has money in one of their accounts and cannot be removed. "
                                 "Pay out or move the balance first.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Hard delete only — no soft-delete fallback. Members with
            # financial history (loan repayments, loan guarantees) are
            # protected at the DB level (LoanRepayment.member /
            # LoanGuarantor.member are PROTECT) specifically to preserve the
            # audit trail. If that protection trips, deletion is permanently
            # blocked for this member — there is no other path to remove them
            # through this endpoint.
            try:
                with transaction.atomic():
                    tenant_user.delete()
            except IntegrityError as e:
                # TenantUser.delete() defers its shared-GlobalUser cleanup to
                # on_commit, so it can no longer be the source of an
                # IntegrityError here — this can only be a genuine
                # LoanRepayment/LoanGuarantor PROTECT hit now. If that ever
                # stops being true, check the constraint name in this log
                # line before trusting the message shown to the caller.
                logger.error(
                    f"Member {kwargs.get('id')} delete blocked by IntegrityError — "
                    f"actual DB error: {e}"
                )
                return Response(
                    {
                        "success": False,
                        "error": "This client has loan repayment or guarantee history and can never be "
                                 "deleted — financial records must be preserved. Clients with no loan "
                                 "history, or only closed loans with no repayments recorded, can be deleted.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            logger.info(f"✅ Member {kwargs.get('id')} permanently deleted")
            return Response(
                {"success": True, "message": "Client permanently deleted."},
                status=status.HTTP_200_OK,
            )

        except Exception:
            logger.exception("❌ Error deleting Member")
            return Response(
                {"success": False, "error": "Something went wrong while deleting this client. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


def _hold_limit_change(request, member, validated):
    """With limit changes under maker-checker, take loan_limit/credit_score out of the
    edit and hold them for approval; the rest of the edit saves as normal."""
    from decimal import Decimal
    from loans.services.action_approval import ApprovalError, Kind, needs_approval, submit
    changes = {}
    if "loan_limit" in validated and validated["loan_limit"] is not None \
            and Decimal(str(validated["loan_limit"])) != (member.loan_limit or Decimal("0")):
        changes["loan_limit"] = str(validated["loan_limit"])
    if "credit_score" in validated and validated["credit_score"] is not None \
            and int(validated["credit_score"]) != (member.credit_score or 0):
        changes["credit_score"] = int(validated["credit_score"])
    tenant_user = getattr(request.user, "tenant_profile", None)
    if not changes or not needs_approval(Kind.LIMIT_CHANGE, tenant_user):
        return ""
    for field in changes:
        validated.pop(field, None)
    parts = [f"loan limit {member.loan_limit} → {changes['loan_limit']}" if "loan_limit" in changes else "",
             f"credit score {member.credit_score} → {changes['credit_score']}" if "credit_score" in changes else ""]
    try:
        submit(Kind.LIMIT_CHANGE, tenant_user=tenant_user, member=member, payload=changes,
               summary=f"{member}: " + ", ".join(p for p in parts if p),
               amount=Decimal(changes["loan_limit"]) if "loan_limit" in changes else None)
    except ApprovalError as exc:
        return str(exc)
    return "The limit/credit score change was sent for approval"

