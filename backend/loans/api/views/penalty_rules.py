"""
A loan product's penalty rules.

  GET/POST      /api/v1/loans/loan-products/<id>/penalty-rules/
  PATCH/DELETE  /api/v1/loans/loan-products/<id>/penalty-rules/<rid>/
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.models import LoanProduct, PenaltyRule
from tenant_accounts.permissions.base import can


class PenaltyRuleSerializer(serializers.ModelSerializer):
    summary = serializers.CharField(source="describe", read_only=True)

    class Meta:
        model = PenaltyRule
        fields = ["id", "name", "kind", "basis", "rate", "amount", "grace_days", "backdate_grace", "frequency", "max_times",
                  "cap_percent", "cap_amount", "applies_from", "is_active", "summary"]

    def validate(self, data):
        merged = {**({f: getattr(self.instance, f) for f in self.Meta.fields if hasattr(self.instance, f)}
                     if self.instance else {}), **data}
        # 0 is allowed: a product with only a 0 rule charges no penalties at all
        # (any active rule replaces the organisation's default penalty).
        if merged.get("basis") == PenaltyRule.Basis.FIXED:
            if merged.get("amount") is None or merged["amount"] < 0:
                raise serializers.ValidationError({"amount": "Enter the penalty amount (0 for none)."})
        elif merged.get("rate") is None or merged["rate"] < 0:
            raise serializers.ValidationError({"rate": "Enter the penalty rate in % (0 for none)."})
        return data


class PenaltyRuleListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", GET="view", POST="change")]

    def get(self, request, id):
        product = get_object_or_404(LoanProduct, pk=id)
        return Response(PenaltyRuleSerializer(product.penalty_rules.all(), many=True).data)

    def post(self, request, id):
        product = get_object_or_404(LoanProduct, pk=id)
        s = PenaltyRuleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        rule = s.save(product=product)
        return Response(PenaltyRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class PenaltyRuleDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", PATCH="change", DELETE="change")]

    def patch(self, request, id, rid):
        rule = get_object_or_404(PenaltyRule, pk=rid, product_id=id)
        s = PenaltyRuleSerializer(rule, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, id, rid):
        # Charges already made stay on the loans; they just stop being added.
        get_object_or_404(PenaltyRule, pk=rid, product_id=id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
