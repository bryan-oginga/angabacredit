# members/api/views/guarantor_views.py
from rest_framework import status
from rest_framework.views import APIView
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from members.models import Member
from members.models.member_gaurantor import MemberGuarantor
from members.api.serializers.gaurantor_serializer import (
    GuarantorReadSerializer,
    GuarantorWriteSerializer,
)


class MemberGuarantorListCreateView(APIView):
    """
    GET  /members/{member_id}/guarantors/        → list all guarantors
    POST /members/{member_id}/guarantors/        → add a new guarantor (multipart)
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_member(self, member_id):
        return get_object_or_404(Member, pk=member_id)

    def get(self, request, member_id):
        member     = self.get_member(member_id)
        guarantors = member.guarantors.all()
        serializer = GuarantorReadSerializer(
            guarantors, many=True, context={"request": request}
        )
        return Response(serializer.data)

    def post(self, request, member_id):
        member     = self.get_member(member_id)
        serializer = GuarantorWriteSerializer(data=request.data, context={"member": member})
        if serializer.is_valid():
            guarantor = serializer.save(member=member)
            return Response(
                GuarantorReadSerializer(guarantor, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MemberGuarantorDetailView(APIView):
    """
    GET    /members/{member_id}/guarantors/{pk}/   → retrieve
    PATCH  /members/{member_id}/guarantors/{pk}/   → partial update (files optional)
    DELETE /members/{member_id}/guarantors/{pk}/   → remove
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_object(self, member_id, pk):
        return get_object_or_404(MemberGuarantor, pk=pk, member_id=member_id)

    def get(self, request, member_id, pk):
        guarantor  = self.get_object(member_id, pk)
        serializer = GuarantorReadSerializer(guarantor, context={"request": request})
        return Response(serializer.data)

    def patch(self, request, member_id, pk):
        guarantor  = self.get_object(member_id, pk)
        serializer = GuarantorWriteSerializer(
            guarantor, data=request.data, partial=True
        )
        if serializer.is_valid():
            updated = serializer.save()
            return Response(
                GuarantorReadSerializer(updated, context={"request": request}).data
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, member_id, pk):
        guarantor = self.get_object(member_id, pk)
        guarantor.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SetPrimaryGuarantorView(APIView):
    """
    POST /members/{member_id}/guarantors/{pk}/set-primary/
    Promotes one guarantor to primary, demotes all others.
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]


    def post(self, request, member_id, pk):
        guarantor = get_object_or_404(MemberGuarantor, pk=pk, member_id=member_id)
        guarantor.is_primary = True
        guarantor.save()   # model.save() handles demotion of others
        return Response(
            GuarantorReadSerializer(guarantor, context={"request": request}).data
        )