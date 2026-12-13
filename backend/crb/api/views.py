"""
/api/v1/crb/

  providers/                   every bureau, with the setup fields it needs (drives the setup form)
  connections/                 the lender's bureau subscriptions (admin only)
  connections/<id>/            edit / remove one
  connections/<id>/test/       check the credentials with the bureau
  checks/?member=&loan=        CRB checks on clients the staffer can see
  checks/  POST                run a check through a bureau (needs the client's consent)
  checks/manual/  POST         record a report read on the bureau's own portal
  checks/<id>/                 one check, with the bureau's full answer
  status/                      for the loan screens: is any bureau connected, which ones
"""
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from crb.api.serializers import CRBConnectionSerializer, CreditCheckDetailSerializer, CreditCheckSerializer
from crb.models import CRBConnection, CreditCheck
from crb.providers.base import ProviderError
from crb.providers.registry import all_providers, known_keys
from crb.services import checks as svc
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, requires_feature
from lendpoint.common.scoping import scope_to_branch
from tenant_accounts.permissions.base import can
from tenant_accounts.permissions.staff import IsBusinessAdmin

FEATURE = requires_feature("crb_reporting")
ADMIN = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin, FEATURE]
PAGE = 50


def _scoped_members(request):
    from members.models import Member
    return scope_to_branch(Member.objects.select_related("tenant_user"), request.tenant_user,
                           "tenant_user__branch", None, "registered_by")


def _scoped_loans(request):
    from loans.models.loan_application import LoanApplication
    return scope_to_branch(LoanApplication.objects.all(), request.tenant_user, "branch", "assigned_officer")


def _error(e: ValidationError):
    return Response({"detail": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)


class ProvidersView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        return Response([cls.describe() for cls in all_providers()])


class ConnectionListView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        return Response(CRBConnectionSerializer(CRBConnection.objects.filter(provider__in=known_keys()), many=True).data)

    def post(self, request):
        ser = CRBConnectionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        conn = ser.save(created_by=request.tenant_user)
        return Response(CRBConnectionSerializer(conn).data, status=status.HTTP_201_CREATED)


class ConnectionDetailView(APIView):
    permission_classes = ADMIN

    def patch(self, request, pk):
        conn = get_object_or_404(CRBConnection, pk=pk)
        ser = CRBConnectionSerializer(conn, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return Response(CRBConnectionSerializer(ser.save()).data)

    def delete(self, request, pk):
        conn = get_object_or_404(CRBConnection, pk=pk)
        try:
            conn.delete()       # past checks keep their result (connection is SET_NULL)
        except ProtectedError:
            conn.is_active = False
            conn.save(update_fields=["is_active"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConnectionTestView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request, pk):
        conn = get_object_or_404(CRBConnection, pk=pk)
        try:
            message = conn.client().test_connection()
        except ProviderError as e:
            return Response({"ok": False, "detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"ok": True, "detail": message})


class StatusView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view"), FEATURE]

    def get(self, request):
        conns = CRBConnection.objects.filter(is_active=True, provider__in=known_keys())
        return Response({
            "connected": conns.exists(),
            "bureaus": [{"provider": c.provider, "name": c.display_name, "is_default": c.is_default} for c in conns],
            "reuse_days": svc.REUSE_DAYS,
        })


class CheckListView(APIView):
    throttle_scope = "staff_write"

    def get_permissions(self):
        action = "crb_check" if self.request.method == "POST" else "view"
        return [p() for p in (IsAuthenticated, HasTenantProfile, can("loans", action), FEATURE)]

    def get(self, request):
        qs = CreditCheck.objects.select_related("member__tenant_user", "loan", "requested_by").filter(
            member__in=_scoped_members(request))
        if request.query_params.get("member"):
            qs = qs.filter(member_id=request.query_params["member"])
        if request.query_params.get("loan"):
            qs = qs.filter(loan_id=request.query_params["loan"])
        return Response(CreditCheckSerializer(qs[:PAGE], many=True).data)

    def _targets(self, request):
        member = get_object_or_404(_scoped_members(request), pk=request.data.get("member"))
        loan = None
        if request.data.get("loan"):
            loan = get_object_or_404(_scoped_loans(request), pk=request.data["loan"])
        return member, loan

    def post(self, request):
        member, loan = self._targets(request)
        try:
            check, reused = svc.run_check(
                member=member, loan=loan, by=request.tenant_user,
                consent=request.data.get("consent") in (True, "true", "1", 1),
                provider=(request.data.get("provider") or "").strip(),
                identity_number=(request.data.get("identity_number") or "").strip(),
                identity_type=(request.data.get("identity_type") or "national_id").strip(),
                force=request.data.get("force") in (True, "true", "1", 1),
            )
        except ValidationError as e:
            return _error(e)
        data = CreditCheckSerializer(check).data
        data["reused"] = reused
        code = status.HTTP_200_OK if reused else status.HTTP_201_CREATED
        if check.status == CreditCheck.Status.FAILED:
            code = status.HTTP_502_BAD_GATEWAY
        return Response(data, status=code)


class ManualCheckView(CheckListView):
    def get_permissions(self):
        return [p() for p in (IsAuthenticated, HasTenantProfile, can("loans", "crb_check"), FEATURE)]

    def post(self, request):
        member, loan = self._targets(request)
        d = request.data

        def num(key, cast=int):
            v = d.get(key)
            if v in (None, ""):
                return None
            try:
                return cast(str(v).replace(",", ""))
            except ValueError:
                raise ValidationError(f"{key.replace('_', ' ').capitalize()} must be a number.")

        try:
            check = svc.record_manual(
                member=member, loan=loan, by=request.tenant_user,
                consent=d.get("consent") in (True, "true", "1", 1),
                provider=(d.get("provider") or "").strip(),
                score=num("score"), grade=(d.get("grade") or "").strip(),
                listing=(d.get("listing") or "").strip().lower(),
                open_accounts=num("open_accounts"), non_performing_accounts=num("non_performing_accounts"),
                total_arrears=num("total_arrears", float), bureau_reference=(d.get("bureau_reference") or "").strip(),
                note=(d.get("note") or "").strip(),
                identity_number=(d.get("identity_number") or "").strip(),
                identity_type=(d.get("identity_type") or "national_id").strip(),
            )
        except ValidationError as e:
            return _error(e)
        return Response(CreditCheckSerializer(check).data, status=status.HTTP_201_CREATED)


class CheckDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view"), FEATURE]

    def get(self, request, pk):
        check = get_object_or_404(
            CreditCheck.objects.select_related("member__tenant_user", "loan", "requested_by").filter(
                member__in=_scoped_members(request)), pk=pk)
        return Response(CreditCheckDetailSerializer(check).data)
