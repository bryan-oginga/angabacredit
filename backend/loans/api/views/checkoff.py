"""
Employer check-off.

  GET/POST      /api/v1/loans/checkoff/employers/
  PATCH/DELETE  /api/v1/loans/checkoff/employers/<id>/
  GET           /api/v1/loans/checkoff/employers/<id>/month/?month=YYYY-MM          schedule + reconciliation
  GET           /api/v1/loans/checkoff/employers/<id>/month/?month=YYYY-MM&format=xlsx  deduction schedule for payroll
  GET           /api/v1/loans/checkoff/incoming/                                    paybill payments from employers
  POST          /api/v1/loans/checkoff/incoming/<suspense_id>/receive/   {month}
  POST          /api/v1/loans/checkoff/remittances/                      {employer, month, amount, received_on, channel, reference}
  GET           /api/v1/loans/checkoff/remittances/<id>/                 with the suggested split
  POST          /api/v1/loans/checkoff/remittances/<id>/allocate/        {lines: [{loan, amount}]}
"""
import io
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.models import CheckoffRemittance
from loans.services import checkoff as svc
from members.models import Employer
from tenant_accounts.permissions.base import can


class EmployerSerializer(serializers.ModelSerializer):
    employees = serializers.SerializerMethodField()

    class Meta:
        model = Employer
        fields = ["id", "name", "code", "contact_name", "contact_phone", "contact_email", "pay_day", "address",
                  "notes", "is_active", "employees"]

    def get_employees(self, obj):
        return obj.employees.count()

    def validate_code(self, value):
        return value.strip().upper()


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except DjangoValidationError as exc:
        raise ValidationError({"detail": exc.messages[0] if exc.messages else str(exc)})


def _month(value):
    try:
        return svc.month_start(value or date.today().isoformat())
    except ValueError:
        raise ValidationError({"month": "Use YYYY-MM."})


def _by(request):
    return getattr(request.user, "email", "")


class EmployerListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", GET="view", POST="change")]

    def get(self, request):
        return Response(EmployerSerializer(Employer.objects.all(), many=True).data)

    def post(self, request):
        s = EmployerSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(EmployerSerializer(s.save()).data, status=status.HTTP_201_CREATED)


class EmployerDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", PATCH="change", DELETE="change")]

    def patch(self, request, pk):
        s = EmployerSerializer(get_object_or_404(Employer, pk=pk), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(EmployerSerializer(s.save()).data)

    def delete(self, request, pk):
        employer = get_object_or_404(Employer, pk=pk)
        if employer.remittances.exists():
            raise ValidationError({"detail": "This employer has remittances — mark it inactive instead."})
        employer.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EmployerMonthView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk):
        employer = get_object_or_404(Employer, pk=pk)
        month = _month(request.query_params.get("month"))
        data = svc.reconciliation(employer, month)
        if request.query_params.get("export") == "xlsx":  # not "format": DRF reserves it for renderers
            return _schedule_xlsx(employer, data)
        return Response(data)


def _schedule_xlsx(employer, data):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Deductions"
    month = date.fromisoformat(data["month"])
    ws.append([f"Loan deductions — {employer.name} — {month:%B %Y}"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"Please remit to our paybill with account number {employer.code}."])
    ws.append([])
    ws.append(["Payroll no.", "Name", "ID number", "Loan", "Arrears", "Due this month", "Total to deduct"])
    for c in ws[4]:
        c.font = Font(bold=True)
    for l in data["lines"]:
        ws.append([l["payroll_number"], l["name"], l["id_number"], l["loan_ref"], float(l["arrears"]),
                   float(l["this_month"]), float(l["expected"])])
    ws.append([])
    ws.append(["", "", "", "", "", "Total", float(data["total_expected"])])
    for col, width in zip("ABCDEFG", (14, 28, 14, 12, 12, 15, 16)):
        ws.column_dimensions[col].width = width
    buf = io.BytesIO()
    wb.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="deductions-{employer.code}-{month:%Y-%m}.xlsx"'
    return response


class IncomingView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request):
        return Response([{"id": item.pk, "amount": str(item.amount), "received_at": item.received_at,
                          "receipt": item.receipt, "payer_name": item.payer_name, "account": item.account_reference, "source": item.source,
                          "employer": {"id": e.pk, "name": e.name, "code": e.code}}
                         for item, e in svc.incoming_payments()])


class ReceiveIncomingView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]

    def post(self, request, pk):
        match = next(((i, e) for i, e in svc.incoming_payments() if i.pk == pk), None)
        if match is None:
            raise ValidationError({"detail": "That payment isn't waiting to be received."})
        item, employer = match
        r = _call(svc.receive_payment, item, employer, _month(request.data.get("month")), by=_by(request))
        return Response(_remittance(r), status=status.HTTP_201_CREATED)


def _remittance(r, with_proposal=False):
    out = {"id": r.pk, "employer": {"id": r.employer_id, "name": r.employer.name, "code": r.employer.code},
           "month": r.period.isoformat(), "amount": str(r.amount), "received_on": r.received_on.isoformat(),
           "channel": r.channel, "reference": r.reference, "notes": r.notes, "allocated": str(r.allocated),
           "unallocated": str(svc.unallocated(r)),
           "allocations": [{"loan_ref": a.loan.application_ref, "name": a.loan.applicant.full_name,
                            "amount": str(a.amount), "at": a.created_at} for a in r.allocations.select_related("loan")]}
    if with_proposal:
        out["proposal"] = svc.proposal(r)
    return out


class RemittanceCreateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]

    def post(self, request):
        d = request.data
        employer = get_object_or_404(Employer, pk=d.get("employer"))
        try:
            received_on = date.fromisoformat(str(d.get("received_on")))
        except ValueError:
            raise ValidationError({"received_on": "Use YYYY-MM-DD."})
        r = _call(svc.record_remittance, employer, _month(d.get("month")), d.get("amount"), received_on,
                  d.get("channel"), d.get("reference", ""), d.get("notes", ""), by=_by(request))
        return Response(_remittance(r, True), status=status.HTTP_201_CREATED)


class RemittanceDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk):
        return Response(_remittance(get_object_or_404(CheckoffRemittance, pk=pk), True))


class RemittanceAllocateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]

    def post(self, request, pk):
        r = get_object_or_404(CheckoffRemittance, pk=pk)
        _call(svc.allocate, r, request.data.get("lines") or [], by=_by(request))
        r.refresh_from_db()
        return Response(_remittance(r, True))
