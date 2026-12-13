import logging

from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from insights.models import FinancialAnalysis
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.assign")


class AssignScoreView(APIView):
    """
    POST /api/v1/insights/financial/{analysis_id}/assign/

    Body: { "member_id": <int> }

    Links a completed FinancialAnalysis to a tenant Member and writes the
    credit score + decision back to that Member record.
    """
    permission_classes = [IsAuthenticated, can("insights", "change"), requires_feature("ai_insights")]

    def post(self, request, analysis_id):
        if not request.user.has_perm("members.can_edit_member_financials"):
            return Response(
                {"error": "Not authorized to assign credit scores."},
                status=403,
            )

        member_id = request.data.get("member_id")
        if not member_id:
            return Response({"error": "member_id is required."}, status=400)

        try:
            analysis = FinancialAnalysis.objects.get(pk=analysis_id)
        except FinancialAnalysis.DoesNotExist:
            return Response({"error": "Analysis not found."}, status=404)

        try:
            from members.models import Member
            member = Member.objects.get(pk=member_id)
        except Member.DoesNotExist:
            return Response({"error": "Client not found in this tenant."}, status=404)
        from lendpoint.common.scoping import member_in_scope
        if not member_in_scope(getattr(request.user, "tenant_profile", None), member):
            return Response({"error": "Client not found in this tenant."}, status=404)

        # Link the analysis
        analysis.member_id = member.pk
        analysis.save(update_fields=["member_id"])

        # Write score + decision to Member
        score    = analysis.credit_score or 0
        decision = analysis.decision or ""

        member.credit_score    = score
        member.credit_decision = decision
        member.save(update_fields=["credit_score", "credit_decision"])

        logger.info(
            "Assigned FinancialAnalysis #%s (score=%s, decision=%s) to Member #%s",
            analysis_id, score, decision, member.pk,
        )

        return Response({
            "message":          f"Credit score assigned to {member.full_name}.",
            "analysis_id":      analysis.id,
            "member_id":        member.pk,
            "member_name":      member.full_name,
            "membership_number": member.membership_number,
            "credit_score":     score,
            "decision":         decision,
        })
