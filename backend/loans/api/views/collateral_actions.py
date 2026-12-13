"""
Repossession, sale and buy-back of a loan's collateral.

  POST /loan-applications/<pk>/collateral/<cid>/repossess/        {on?}
  POST /loan-applications/<pk>/collateral/<cid>/sell/             {sold_on, sale_price, sale_costs?, buyer_name?,
                                                                   buyer_phone?, reference?, apply_to_loan?,
                                                                   write_off_shortfall?}
  GET  /loan-applications/<pk>/collateral/<cid>/buy-back/quote/   ?on=YYYY-MM-DD
  POST /loan-applications/<pk>/collateral/<cid>/buy-back/         {waiver_type, waiver_value, reason}
  POST /collateral-buy-backs/<id>/approve/ | reject/ | cancel/     {note?}
  GET  /collateral-buy-backs/?status=pending                       for the admin's approval list
"""
from datetime import date

from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.api.views.loan_records import LoanCollateralSerializer
from loans.models import CollateralBuyBack, LoanApplication, LoanCollateral
from loans.services import collateral_buyback, collateral_sale
from settings.utils import tenant_localdate
from tenant_accounts.permissions.base import can
from tenant_accounts.permissions.staff import IsBusinessAdmin


def _who(request):
    return getattr(request.user, "email", None) or str(request.user)


def _date(value, default=None):
    if not value:
        return default or tenant_localdate()
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError("Use a date like 2026-11-20.")


def _dec(value):
    from decimal import Decimal, InvalidOperation
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _error(e):
    return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)


class _ItemView(APIView):
    def item(self, request, pk, cid):
        loan = get_object_or_404(LoanApplication, pk=pk)
        if not CanViewLoan().has_object_permission(request, self, loan):
            from django.http import Http404
            raise Http404
        return get_object_or_404(LoanCollateral.objects.select_related("loan"), pk=cid, loan=loan)


class CollateralRepossessView(_ItemView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change")]

    def post(self, request, pk, cid):
        try:
            item = collateral_sale.repossess(self.item(request, pk, cid), on=_date(request.data.get("on")),
                                             market_value=request.data.get("market_value"),
                                             market_value_source=request.data.get("market_value_source", ""),
                                             performed_by=_who(request))
        except ValidationError as e:
            return _error(e)
        return Response(LoanCollateralSerializer(item).data)


class CollateralSellView(_ItemView):
    # Posts the proceeds as a repayment, so it needs the repay permission too.
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change"), can("loans", "repay")]

    def post(self, request, pk, cid):
        d = request.data
        flag = lambda k, default: str(d.get(k, default)).lower() in ("1", "true", "yes", "on")
        item = self.item(request, pk, cid)
        if flag("write_off_shortfall", False) and not request.tenant_user.has_module_perm("loans", "write_off"):
            return Response({"detail": "Only staff who can write off loans can write off the shortfall."},
                            status=status.HTTP_403_FORBIDDEN)
        from loans.services.action_approval import Kind, hold_if_required
        held = hold_if_required(request, Kind.COLLATERAL_SALE, loan=item.loan, object_id=item.pk,
                                amount=_dec(d.get("sale_price")),
                                summary=f"{item.loan.application_ref}: sell {item.name} for {d.get('sale_price')} "
                                        f"to {d.get('buyer_name') or '—'}.")
        if held:
            return held
        try:
            item = collateral_sale.sell(
                item, sold_on=_date(d.get("sold_on")), sale_price=d.get("sale_price"), sale_costs=d.get("sale_costs"),
                buyer_name=d.get("buyer_name", ""), buyer_phone=d.get("buyer_phone", ""),
                reference=d.get("reference", ""), apply_to_loan=flag("apply_to_loan", True),
                write_off_shortfall=flag("write_off_shortfall", False),
                market_value=d.get("market_value"), market_value_source=d.get("market_value_source", ""),
                below_market_reason=d.get("below_market_reason", ""),
                is_admin=getattr(request.tenant_user, "role", "") == "business_admin", performed_by=_who(request),
            )
        except ValidationError as e:
            return _error(e)
        return Response(LoanCollateralSerializer(item).data)


class CollateralBuyBackQuoteView(_ItemView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk, cid):
        try:
            return Response(collateral_buyback.quote(self.item(request, pk, cid), _date(request.query_params.get("on"))))
        except ValidationError as e:
            return _error(e)


class CollateralBuyBackRequestView(_ItemView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change")]

    def post(self, request, pk, cid):
        d = request.data
        tu = request.tenant_user
        try:
            bb = collateral_buyback.request(
                self.item(request, pk, cid), on=tenant_localdate(), waiver_type=d.get("waiver_type", "none"),
                waiver_value=d.get("waiver_value", 0), reason=d.get("reason", ""), requested_by=_who(request),
                is_admin=getattr(tu, "role", "") == "business_admin",
            )
        except ValidationError as e:
            return _error(e)
        return Response(_bb(bb), status=status.HTTP_201_CREATED)


def _bb(bb):
    return {
        "id": bb.id, "status": bb.status, "status_display": bb.get_status_display(),
        "loan": bb.loan_id, "loan_ref": bb.loan.application_ref, "client": bb.loan.applicant.full_name,
        "collateral": bb.collateral_id, "item": bb.collateral.name, "quoted_on": bb.quoted_on,
        "balance": str(bb.balance), "waiver_type": bb.waiver_type, "waiver_value": str(bb.waiver_value),
        "waiver_amount": str(bb.waiver_amount), "amount_to_pay": str(bb.amount_to_pay), "reason": bb.reason,
        "requested_by": bb.requested_by, "decided_by": bb.decided_by, "decision_note": bb.decision_note,
        "created_at": bb.created_at,
    }


class BuyBackListView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request):
        qs = CollateralBuyBack.objects.select_related("loan__applicant__tenant_user", "collateral")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return Response([_bb(b) for b in qs[:100]])


class BuyBackDecisionView(APIView):
    """approve / reject: admins only. cancel: anyone who can change loans."""

    def get_permissions(self):
        if self.kwargs.get("action") == "cancel":
            return [IsAuthenticated(), HasTenantProfile(), can("loans", "change")()]
        return [IsAuthenticated(), HasTenantProfile(), IsBusinessAdmin()]

    def post(self, request, pk, action):
        bb = get_object_or_404(CollateralBuyBack.objects.select_related("loan", "collateral"), pk=pk)
        note = (request.data.get("note") or "").strip()
        try:
            if action == "approve":
                bb = collateral_buyback.approve(bb, decided_by=_who(request), note=note)
            elif action == "reject":
                bb = collateral_buyback.reject(bb, decided_by=_who(request), note=note)
            elif action == "cancel":
                bb = collateral_buyback.cancel(bb, performed_by=_who(request))
            else:
                return Response({"detail": "Unknown action."}, status=status.HTTP_404_NOT_FOUND)
        except ValidationError as e:
            return _error(e)
        bb.refresh_from_db()
        return Response(_bb(bb))
