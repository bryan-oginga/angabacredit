from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from members.models.member import Member
from loans.models.loan_application import LoanApplication
from portal.api.serializers.loans_serializer import MemberLoanSerializer
from portal.api.serializers.loan_detail_serializer import MemberLoanDetailSerializer
from portal.api.views.mixins import MemberResolveMixin


class MemberLoansView(MemberResolveMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        member, err = self.resolve_member(request)
        if err:
            return err

        loans = (
            LoanApplication.objects
            .filter(applicant=member)
            .prefetch_related("repayment_schedule")
            .select_related("loan_product")
            .order_by("-application_date")
        )
        return Response(MemberLoanSerializer(loans, many=True).data)


class MemberLoanDetailView(MemberResolveMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, ref):
        member, err = self.resolve_member(request)
        if err:
            return err

        try:
            loan = (
                LoanApplication.objects
                .prefetch_related("repayment_schedule", "guarantors")
                .select_related("loan_product")
                .get(application_ref=ref, applicant=member)
            )
        except LoanApplication.DoesNotExist:
            return Response({"detail": "Loan not found."}, status=404)

        return Response(MemberLoanDetailSerializer(loan).data)