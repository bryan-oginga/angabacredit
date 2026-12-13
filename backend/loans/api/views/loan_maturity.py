"""
At-maturity action for one loan (loans.services.maturity_service).

    GET  /loan-applications/<pk>/maturity-action/
    POST /loan-applications/<pk>/maturity-action/   {"action": "" | "none" | "flag" | "penalty" |
                                                      "rollover" | "rollover_penalty" | "write_off"}

"" = use the product's setting; "none" = nothing automatic for this loan.
Choosing write-off needs the write-off permission as well.
"""
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct
from loans.services import maturity_service
from tenant_accounts.permissions.base import can

CHOICES = {"", "none", *maturity_service.ACTIONS}


def maturity_info(loan):
    product = loan.loan_product
    when = maturity_service.action_date(loan)
    return {
        "action": loan.maturity_action or "",
        "product_action": product.maturity_action if product else "",
        "client_action": getattr(loan.applicant, "maturity_action", "") or "",
        "effective_action": maturity_service.effective_action(loan),
        "choices": [{"value": v, "label": l} for v, l in LoanProduct.MaturityAction.choices if v],
        "maturity_date": maturity_service.maturity_date(loan),
        "runs_on": when,
        "actioned_on": loan.maturity_actioned_on,
        "grace_days": maturity_service.grace_days(loan),
        "loan_grace_days": loan.maturity_grace_days,          # None = the product's
        "product_grace_days": product.maturity_grace_days if product else 0,
        "cycle": _cycle(loan),
    }


def _cycle(loan):
    if maturity_service.effective_action(loan) not in ("cycle", "cycle_carry"):
        return None
    from loans.services.cycle_service import preview
    return preview(loan)


def _set_cycle(loan, data):
    """cycle_rate (% per period, blank = from the loan) and cycle_days (blank = one month / product term)."""
    from decimal import Decimal, InvalidOperation
    fields = []
    if "cycle_rate" in data:
        raw = str(data.get("cycle_rate") or "").strip()
        try:
            loan.cycle_rate = Decimal(raw) if raw else None
        except InvalidOperation:
            raise ValueError("Enter the interest rate per period as a number.")
        if loan.cycle_rate is not None and not (0 <= loan.cycle_rate <= 1000):
            raise ValueError("The interest rate per period must be between 0 and 1000%.")
        fields.append("cycle_rate")
    if "cycle_days" in data:
        raw = str(data.get("cycle_days") or "").strip()
        if raw and (not raw.isdigit() or not 1 <= int(raw) <= 366):
            raise ValueError("The period length must be 1–366 days, or blank for monthly.")
        loan.cycle_days = int(raw) if raw else None
        fields.append("cycle_days")
    if "maturity_grace_days" in data:
        raw = str(data.get("maturity_grace_days") if data.get("maturity_grace_days") is not None else "").strip()
        if raw and (not raw.isdigit() or int(raw) > 365):
            raise ValueError("Grace days must be 0–365, or blank for the product's.")
        loan.maturity_grace_days = int(raw) if raw else None
        fields.append("maturity_grace_days")
    return fields


class LoanMaturityActionView(APIView):

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasTenantProfile(), can("loans", "view")(), CanViewLoan()]
        return [IsAuthenticated(), HasTenantProfile(), can("loans", "change")(), CanViewLoan()]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        self.check_object_permissions(request, loan)
        return Response(maturity_info(loan))

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        self.check_object_permissions(request, loan)
        action = str(request.data.get("action") or "").strip()
        if action not in CHOICES:
            return Response({"detail": "Choose one of the at-maturity actions."}, status=status.HTTP_400_BAD_REQUEST)
        if action == "write_off":
            tu = request.tenant_user
            if not tu.has_module_perm("loans", "write_off"):
                return Response({"detail": "Only staff who can write off loans can choose write-off."},
                                status=status.HTTP_403_FORBIDDEN)
        if loan.maturity_actioned_on:
            return Response({"detail": "The at-maturity action already ran for this loan."},
                            status=status.HTTP_400_BAD_REQUEST)
        before = maturity_service.effective_action(loan)
        try:
            cycle_fields = _set_cycle(loan, request.data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        loan.maturity_action = action
        loan.save(update_fields=["maturity_action", *cycle_fields])
        after = maturity_service.effective_action(loan)
        labels = dict(LoanProduct.MaturityAction.choices)
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=(f"At-maturity action changed from '{labels.get(before, 'Nothing automatic')}' to "
                         f"'{labels.get(after, 'Nothing automatic')}'"
                         + (" (product default)" if action == "" else "") + "."),
            performed_by=getattr(request.user, "email", None) or str(request.user),
            metadata={"maturity_action": action, "cycle_rate": str(loan.cycle_rate), "cycle_days": loan.cycle_days},
        )
        return Response(maturity_info(loan))
