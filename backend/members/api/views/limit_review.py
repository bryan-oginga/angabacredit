import logging
from decimal import Decimal

from rest_framework import generics
from rest_framework.response import Response

from lendpoint.common.permissions.base import IsAuthenticated
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from members.models.member import Member
from members.services.limit_review_service import LimitReviewService
from tenant_accounts.permissions.base import can

logger = logging.getLogger(__name__)


class _MemberLookupMixin(BranchScopedQuerysetMixin):
    lookup_field = "id"
    lookup_url_kwarg = "member_id"
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    members_scoped = True
    agent_lookup = "registered_by"

    def get_queryset(self):
        return self.scope_to_branch(Member.objects.all())


class MemberLimitReviewView(_MemberLookupMixin, generics.GenericAPIView):
    """
    GET /api/v1/members/<member_id>/limit-review/

    Repayment track record in LendPoint + the suggested next loan limit.
    """
    permission_classes = [IsAuthenticated, can("members", "view")]

    def get(self, request, member_id):
        return Response(LimitReviewService.review(self.get_object()))


class ApplyMemberLimitReviewView(_MemberLookupMixin, generics.GenericAPIView):
    """
    POST /api/v1/members/<member_id>/limit-review/apply/

    Sets the member's loan limit to the suggestion. The suggestion is
    recomputed here rather than taken from the request, so the client can't
    apply an amount the review didn't produce.
    """
    # Same permission as editing loan_limit on the client edit form.
    permission_classes = [IsAuthenticated, can("members", "change")]

    def post(self, request, member_id):
        member = self.get_object()
        review = LimitReviewService.review(member)
        if review["action"] == "no_history":
            return Response({"detail": review["reason"]}, status=400)

        from loans.services.action_approval import Kind, hold_if_required
        held = hold_if_required(request, Kind.LIMIT_CHANGE, member=member,
                                payload={"loan_limit": str(review["suggested_limit"])},
                                amount=Decimal(str(review["suggested_limit"])),
                                summary=f"{member}: loan limit {member.loan_limit} → {review['suggested_limit']} "
                                        f"(limit review)")
        if held:
            return held
        previous = member.loan_limit
        member.loan_limit = Decimal(str(review["suggested_limit"]))
        member.save(update_fields=["loan_limit"])
        logger.info(
            "Limit review applied to member #%s by user #%s: %s → %s (%s)",
            member.pk, request.user.pk, previous, member.loan_limit, review["action"],
        )
        return Response({**review, "current_limit": float(member.loan_limit)})
