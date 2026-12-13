# insights/api/views/assign_loan_limit.py

import logging
from rest_framework.response import Response
from rest_framework.views import APIView
from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from insights.models import FinancialAnalysis
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.assign")


class AssignLoanLimitView(APIView):
    """
    POST /api/v1/insights/financial/{analysis_id}/assign-loan-limit/
    Body: { "member_id": <int>, "loan_limit": <decimal> }
    """
    permission_classes = [IsAuthenticated, can("insights", "change"), requires_feature("ai_insights")]

    def post(self, request, analysis_id):
        if not request.user.has_perm("members.can_edit_member_financials"):
            return Response(
                {"error": "Not authorized to assign loan limits."},
                status=403,
            )

        member_id  = request.data.get("member_id")
        loan_limit = request.data.get("loan_limit")

        if not member_id:
            return Response({"error": "member_id is required."}, status=400)
        if loan_limit is None:
            return Response({"error": "loan_limit is required."}, status=400)

        try:
            loan_limit = float(loan_limit)
            if loan_limit < 0:
                raise ValueError
        except (ValueError, TypeError):
            return Response({"error": "loan_limit must be a positive number."}, status=400)

        try:
            analysis = FinancialAnalysis.objects.get(pk=analysis_id)
        except FinancialAnalysis.DoesNotExist:
            return Response({"error": "Analysis not found."}, status=404)

        try:
            from members.models import Member
            member = Member.objects.get(pk=member_id)
        except Member.DoesNotExist:
            return Response({"error": "Client not found."}, status=404)
        from lendpoint.common.scoping import member_in_scope
        if not member_in_scope(getattr(request.user, "tenant_profile", None), member):
            return Response({"error": "Client not found."}, status=404)

        member.loan_limit = loan_limit
        member.save(update_fields=["loan_limit"])

        logger.info(
            "Assigned loan limit %s to Member #%s from FinancialAnalysis #%s",
            loan_limit, member.pk, analysis_id,
        )

        return Response({
            "message":           f"Loan limit assigned to {member.full_name}.",
            "analysis_id":       analysis.id,
            "member_id":         member.pk,
            "member_name":       member.full_name,
            "membership_number": member.membership_number,
            "loan_limit":        str(member.loan_limit),
        })