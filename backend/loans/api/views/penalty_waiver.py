"""
Penalties on a loan, and waiving them.

  GET   /api/v1/loans/loan-applications/<pk>/penalties/          penalty rows: charged, paid, unpaid
  POST  /api/v1/loans/loan-applications/<pk>/penalties/waive/    {rows?: [id, ...], reason, stop_future?}
                                                                 rows omitted = waive every unpaid penalty
  POST  /api/v1/loans/loan-applications/<pk>/charges/            {kind: penalty|fee, amount, reason, date?}
                                                                 add a penalty or fee by hand
"""
import datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.api.views.loan_records import _loan
from loans.services import manual_charge, penalty_waiver
from loans.services.action_approval import Kind, hold_if_required
from tenant_accounts.permissions.base import can


def _amount(value):
    from decimal import Decimal, InvalidOperation
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _summary(loan):
    rows = penalty_waiver.penalties(loan)
    return {
        "rows": rows,
        "total_unpaid": str(sum((r["unpaid"] for r in rows), penalty_waiver.ZERO)),
        # penalty_waived only stops the daily penalty rules. A loan on "roll into the next period
        # (penalty)" (migrated loans, usually) is still charged by that, so don't say otherwise.
        "penalties_stopped": loan.penalty_waived and not _penalised_at_maturity(loan),
    }


def _penalised_at_maturity(loan):
    from loans.services import charge_stop, maturity_service
    if maturity_service.effective_action(loan) not in ("penalty", "rollover_penalty", "cycle"):
        return False
    return (loan.loan_product.maturity_penalty_value or 0) > 0 and not charge_stop.stopped(loan)


class LoanPenaltiesView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk):
        return Response(_summary(_loan(request, self, pk)))


class WaivePenaltiesView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "waive_penalty")]

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        rows = request.data.get("rows")
        if rows is not None and not isinstance(rows, list):
            raise ValidationError({"rows": "A list of penalty row ids."})
        held = hold_if_required(request, Kind.WAIVE_PENALTY, loan=loan,
                                summary=f"{loan.application_ref}: waive "
                                        f"{'selected' if rows else 'all outstanding'} penalties. "
                                        f"Reason: {request.data.get('reason') or '—'}")
        if held:
            return held
        try:
            waived = penalty_waiver.waive(
                loan, row_ids=rows, reason=request.data.get("reason"),
                waived_by=request.user.tenant_profile.full_name,
                stop_future=bool(request.data.get("stop_future")),
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages[0]})
        loan.refresh_from_db()
        return Response({"waived": str(waived), "outstanding_balance": str(loan.outstanding_balance),
                         **_summary(loan)})


class LoanChargeView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "charge")]

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        when = request.data.get("date")
        try:
            when = datetime.date.fromisoformat(when) if when else None
        except ValueError:
            raise ValidationError({"date": "Use YYYY-MM-DD."})
        held = hold_if_required(request, Kind.CHARGE, loan=loan, amount=_amount(request.data.get("amount")),
                                summary=f"{loan.application_ref}: add {request.data.get('kind') or 'charge'} of "
                                        f"{request.data.get('amount')}. Reason: {request.data.get('reason') or '—'}")
        if held:
            return held
        try:
            manual_charge.charge(
                loan, kind=request.data.get("kind"), amount=request.data.get("amount"),
                reason=request.data.get("reason"), date=when,
                charged_by=request.user.tenant_profile.full_name,
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages[0]})
        loan.refresh_from_db()
        return Response({"outstanding_balance": str(loan.outstanding_balance), **_summary(loan)}, status=201)
