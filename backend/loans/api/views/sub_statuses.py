"""
Loan sub-statuses (loans.LoanSubStatus).

  GET           /api/v1/loans/sub-statuses/            every sub-status, with how many loans use it and their balance
  POST          /api/v1/loans/sub-statuses/            business admin   {"name", "group", "colour", "description", "auto_apply"}
  PATCH/DELETE  /api/v1/loans/sub-statuses/<id>/       business admin   (delete only while no loan has it; else switch it off)
  POST          /api/v1/loans/loan-applications/<pk>/sub-status/   loans.change_sub_status   {"sub_status": id|null, "note"}

Moving a loan into Defaulted is the write-off (POST …/write-off/ with "sub_status").
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models import LoanApplication, LoanSubStatus
from loans.services import sub_status as subs
from tenant_accounts.permissions.base import can


class LoanSubStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanSubStatus
        fields = ["id", "name", "group", "colour", "description", "auto_apply", "order", "is_active"]
        read_only_fields = ["id"]
        validators = []

    def validate_name(self, value):
        value = " ".join((value or "").split())
        if not value:
            raise serializers.ValidationError("Give the sub-status a name.")
        return value

    def validate_colour(self, value):
        if value not in LoanSubStatus.COLOURS:
            raise serializers.ValidationError(f"Choose one of: {', '.join(LoanSubStatus.COLOURS)}.")
        return value

    def validate(self, data):
        group = data.get("group") or getattr(self.instance, "group", None)
        if self.instance is not None and "group" in data and data["group"] != self.instance.group \
                and self.instance.loans.exists():
            raise serializers.ValidationError({"group": "Loans already have this sub-status, so it can't move to "
                                                        "another status. Add a new one instead."})
        name = data.get("name") or getattr(self.instance, "name", "")
        clash = LoanSubStatus.objects.annotate(n=Lower("name")).filter(group=group, n=name.lower())
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"name": "There's already a sub-status with this name here."})
        auto = data.get("auto_apply", getattr(self.instance, "auto_apply", ""))
        if auto == LoanSubStatus.AutoApply.ROLLOVER and group != LoanSubStatus.Group.CLOSED:
            raise serializers.ValidationError({"auto_apply": "A rolled-over loan is closed, so this only works on a "
                                                             "Closed sub-status."})
        if auto:
            taken = LoanSubStatus.objects.filter(group=group, auto_apply=auto)
            if self.instance is not None:
                taken = taken.exclude(pk=self.instance.pk)
            if taken.exists():
                raise serializers.ValidationError({"auto_apply": f"'{taken.first().name}' is already set "
                                                                 "automatically for this."})
        return data


def _admin(request):
    me = getattr(request.user, "tenant_profile", None)
    if me is None or me.role != "business_admin":
        raise PermissionDenied("Only the business admin can do this.")


def _payload(qs):
    used = subs.usage()
    out = []
    for s in qs:
        row = LoanSubStatusSerializer(s).data
        u = used.get(s.pk, {})
        row.update(loans=u.get("loans", 0), balance=str(u.get("balance", "0.00")))
        out.append(row)
    return out


class LoanSubStatusListView(APIView):
    """Anyone who can see loans reads them (filters, pills); only the admin adds."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", GET="view", POST="view")]

    def get(self, request):
        return Response({
            "results": _payload(LoanSubStatus.objects.all()),
            "groups": [{"value": v, "label": l} for v, l in LoanSubStatus.Group.choices],
            "colours": LoanSubStatus.COLOURS,
            "auto_apply": [{"value": v, "label": l} for v, l in LoanSubStatus.AutoApply.choices if v],
        })

    def post(self, request):
        _admin(request)
        s = LoanSubStatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        group = s.validated_data["group"]
        last = LoanSubStatus.objects.filter(group=group).order_by("-order").first()
        obj = s.save(order=(last.order + 1) if last else 0)
        return Response(_payload([obj])[0], status=status.HTTP_201_CREATED)


class LoanSubStatusDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def patch(self, request, pk):
        _admin(request)
        obj = get_object_or_404(LoanSubStatus, pk=pk)
        s = LoanSubStatusSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(_payload([s.save()])[0])

    def delete(self, request, pk):
        _admin(request)
        obj = get_object_or_404(LoanSubStatus, pk=pk)
        if obj.loans.exists():
            return Response({"detail": f"{obj.loans.count()} loan(s) have '{obj.name}' (now or in the past), so "
                                       "it can't be deleted. Switch it off instead."},
                            status=status.HTTP_400_BAD_REQUEST)
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoanSubStatusSetView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change_sub_status"), CanViewLoan]

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        performed_by = getattr(request.user, "email", None) or str(request.user)
        try:
            loan = subs.set_sub_status(loan, request.data.get("sub_status"), performed_by=performed_by,
                                       note=request.data.get("note") or "")
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        sub = loan.effective_sub_status
        return Response({"sub_status": sub.as_dict() if sub else None, "sub_status_set_on": loan.sub_status_set_on})


class LoanProductChangeView(APIView):
    """POST /loan-applications/<pk>/product/  {"loan_product": id, "note"} — business admin only.
    Moves a migrated opening-balance loan to another product (loans.services.change_product)."""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewLoan]

    def post(self, request, pk):
        from loans.services.change_product import change_product
        _admin(request)
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        performed_by = getattr(request.user, "email", None) or str(request.user)
        try:
            loan = change_product(loan, request.data.get("loan_product"), performed_by=performed_by,
                                  note=request.data.get("note") or "")
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"loan_product": {"id": loan.loan_product_id, "name": loan.loan_product.name}})
