# members/api/views/next_of_kin_views.py
from rest_framework import status
from rest_framework.views import APIView
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from members.models import Member
from members.models.member_next_of_kin import MemberNextOfKin
from members.api.serializers.next_of_kin_serializer import (
    NextOfKinReadSerializer,
    NextOfKinWriteSerializer,
)


class MemberNextOfKinListCreateView(APIView):
    """
    GET  /members/{member_id}/next-of-kin/        → list all next-of-kin
    POST /members/{member_id}/next-of-kin/        → add a new next-of-kin
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]


    def get_member(self, member_id):
        return get_object_or_404(Member, pk=member_id)

    def get(self, request, member_id):
        member = self.get_member(member_id)
        kin = member.next_of_kin.all()
        serializer = NextOfKinReadSerializer(kin, many=True, context={"request": request})
        return Response(serializer.data)

    def post(self, request, member_id):
        member = self.get_member(member_id)
        serializer = NextOfKinWriteSerializer(data=request.data)
        if serializer.is_valid():
            kin = serializer.save(member=member)
            return Response(
                NextOfKinReadSerializer(kin, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MemberNextOfKinDetailView(APIView):
    """
    GET    /members/{member_id}/next-of-kin/{pk}/   → retrieve
    PATCH  /members/{member_id}/next-of-kin/{pk}/   → partial update
    DELETE /members/{member_id}/next-of-kin/{pk}/   → remove
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]


    def get_object(self, member_id, pk):
        return get_object_or_404(MemberNextOfKin, pk=pk, member_id=member_id)

    def get(self, request, member_id, pk):
        kin = self.get_object(member_id, pk)
        return Response(NextOfKinReadSerializer(kin, context={"request": request}).data)

    def patch(self, request, member_id, pk):
        kin = self.get_object(member_id, pk)
        serializer = NextOfKinWriteSerializer(kin, data=request.data, partial=True)
        if serializer.is_valid():
            updated = serializer.save()
            return Response(NextOfKinReadSerializer(updated, context={"request": request}).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, member_id, pk):
        kin = self.get_object(member_id, pk)
        kin.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SetPrimaryNextOfKinView(APIView):
    """
    POST /members/{member_id}/next-of-kin/{pk}/set-primary/
    Promotes one next-of-kin to primary, demotes all others.
    """
    # Staff only — one client's KYC/guarantor/next-of-kin data. Members see
    # their own details through /auth/profile/ and /portal/*, never these.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]


    def post(self, request, member_id, pk):
        kin = get_object_or_404(MemberNextOfKin, pk=pk, member_id=member_id)
        kin.is_primary = True
        kin.save()   # model.save() handles demotion of others
        return Response(NextOfKinReadSerializer(kin, context={"request": request}).data)
