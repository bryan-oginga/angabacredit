"""
Early settlement on a loan.

  GET   /api/v1/loans/loan-applications/<pk>/settlement/quote/?date=YYYY-MM-DD&interest=prorata&fees=all
  GET   /api/v1/loans/loan-applications/<pk>/settlement/          the loan's settlements
  POST  /api/v1/loans/loan-applications/<pk>/settlement/          {date, interest_mode, fee_mode} — apply
  POST  /api/v1/loans/loan-applications/<pk>/settlement/cancel/   undo the one awaiting payment
"""
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.api.views.loan_records import _loan
from loans.models import LoanSettlement
from loans.services import settlement_service as svc
from tenant_accounts.permissions.base import can


def _date(value):
    if not value:
        from settings.utils import tenant_localdate
        return tenant_localdate()
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({"date": "Use YYYY-MM-DD."})


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except DjangoValidationError as exc:
        raise ValidationError({"detail": exc.messages[0] if exc.messages else str(exc)})


def _out(s):
    return {"id": s.pk, "settle_on": s.settle_on, "interest_mode": s.interest_mode, "fee_mode": s.fee_mode,
            "amount": str(s.amount), "status": s.status, "quote": s.quote, "created_by": s.created_by,
            "created_at": s.created_at, "cancelled_at": s.cancelled_at}


class SettlementQuoteView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk):
        loan = _loan(request, self, pk)
        q = request.query_params
        return Response(_call(svc.quote, loan, _date(q.get("date")), q.get("interest") or None, q.get("fees") or None))


class SettlementView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", GET="view", POST="change")]

    def get(self, request, pk):
        loan = _loan(request, self, pk)
        return Response([_out(s) for s in loan.settlements.all()])

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        d = request.data
        s = _call(svc.apply, loan, _date(d.get("date")), d.get("interest_mode") or None, d.get("fee_mode") or None,
                  performed_by=getattr(request.user, "email", ""))
        return Response(_out(s), status=status.HTTP_201_CREATED)


class SettlementCancelView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change")]

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        s = loan.settlements.filter(status=LoanSettlement.Status.APPLIED).first()
        if s is None:
            raise ValidationError({"detail": "There's no settlement awaiting payment on this loan."})
        return Response(_out(_call(svc.cancel, s, performed_by=getattr(request.user, "email", ""))))
