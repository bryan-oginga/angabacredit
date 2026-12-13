"""
/api/v1/payroll/

  Employees (payroll.view to read, payroll.change to edit)
    GET/POST            employees/                    ?status=active|exited&q=
    GET/PATCH/DELETE    employees/<id>/               delete only before their first payslip; otherwise exit them
    POST                employees/<id>/exit/          {date_left}
    GET                 employees/<id>/loans/         the linked client's open loans (for a loan deduction)
    GET/POST            employees/<id>/items/         allowances and deductions
    PATCH/DELETE        items/<id>/
    GET                 employees/<id>/payslips/
    GET                 employees/<id>/p9/?year=      P9 PDF
    GET                 options/                      staff not yet on payroll, branches, choices, rates,
                                                      country, statutory deductions (outside Kenya)

  Statutory deductions outside Kenya (payroll.view to read, payroll.change to edit)
    GET/POST            statutory/
    PATCH/DELETE        statutory/<id>/
    POST                statutory/load-defaults/      {country} — that country's starting deductions

  Payrolls
    GET/POST            runs/                         {period: "YYYY-MM"}               (view / change)
    GET                 runs/<id>/                    with payslips                     (view)
    POST                runs/<id>/calculate/          rebuild a draft                   (change)
    POST                runs/<id>/approve/ | reopen/                                    (approve)
    POST                runs/<id>/cancel/                                               (change)
    POST                runs/<id>/pay/                {pay_date, paid_from, reference}  (pay)
    POST                runs/<id>/email/              (re)send payslips not yet emailed (pay)
    GET                 runs/<id>/export/<key>/       CSV: summary payments, and in Kenya p10 nssf shif housing_levy (view)
    GET                 payslips/<id>/pdf/                                              (view)
    GET/PUT             settings/                                                       (view / change)

  The signed-in employee's own (any staff member on the payroll)
    GET                 mine/                         paid payslips
    GET                 mine/<id>/pdf/
    GET                 mine/p9/?year=

All of it needs the organisation's "payroll" feature switched on.
"""
from datetime import date

from django.db import connection
from django.db.models import Max, Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from payroll.api.serializers import (
    EmployeeSerializer, MarkPaidSerializer, OwnPayslipSerializer, PayItemSerializer, PayrollRunSerializer,
    PayrollSettingsSerializer, PayslipSerializer, RunCreateSerializer, StatutoryDeductionSerializer,
)
from payroll.models import (
    Employee, EmploymentType, PayItem, PayrollRun, PayrollSettings, Payslip, StatutoryDeduction, statutory_defaults,
)
from payroll.services import statutory as st
from payroll.services.country_presets import PRESETS, load_preset
from payroll.services.payroll_service import (
    PayrollError, PayrollService, blocking_problems, kenya_rules, payroll_country,
)
from tenant_accounts.permissions.base import can


class PayrollEnabled(BasePermission):
    """Payroll is an add-on: unlike most features it must be switched on explicitly (no fail-open)."""
    message = "Payroll isn't switched on for your organisation. Contact LendPoint support to turn it on."

    def has_permission(self, request, view):
        from settings.models.tenant_features import TenantFeatures
        return TenantFeatures.for_tenant().features.get("payroll") is True


def perms(GET=None, POST=None, PATCH=None, PUT=None, DELETE=None):
    table = {"GET": GET, "POST": POST, "PATCH": PATCH, "PUT": PUT, "DELETE": DELETE}

    def get_permissions(self):
        action = table.get(self.request.method) or "view"
        return [IsAuthenticated(), PayrollEnabled(), can("payroll", action)()]
    return get_permissions


def _err(exc, code=400):
    return Response({"detail": str(exc)}, status=code)


def _pdf(data, filename):
    resp = HttpResponse(data, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def _log(action, summary, obj_type, obj_id, label=""):
    from tenantaudit.activity import log_event
    log_event("staff", action, summary, object_type=obj_type, object_id=obj_id, object_label=label)


# ─── Options ─────────────────────────────────────────────────────────────────

KENYA_ONLY = "P9s and Kenyan returns are only for organisations in Kenya."


def country_info():
    """What the payroll screens need to know about the organisation's country."""
    from settings.models.localization_settings import COUNTRIES
    code = payroll_country()
    kenya = code == "KE"
    return {
        "country": code,
        "country_name": (COUNTRIES.get(code) or {}).get("name", code),
        "kenya_rules": kenya,
        "has_defaults": not kenya and code in PRESETS,
        "statutory": [] if kenya else StatutoryDeductionSerializer(StatutoryDeduction.objects.all(), many=True).data,
    }


def rates_summary(period):
    if not kenya_rules():
        return None
    r = st.rates_for(period)
    return {
        "effective": r.effective.isoformat(),
        "paye_bands": [{"up_to": str(u) if u is not None else None, "rate": str(rate)} for u, rate in r.paye_bands],
        "personal_relief": str(r.personal_relief),
        "nssf_rate": str(r.nssf_rate), "nssf_lower_limit": str(r.nssf_lower_limit),
        "nssf_upper_limit": str(r.nssf_upper_limit), "nssf_max": str(st.nssf(r.nssf_upper_limit, r)),
        "shif_rate": str(r.shif_rate), "shif_minimum": str(r.shif_minimum),
        "housing_levy_rate": str(r.housing_levy_rate), "withholding_rate": str(r.withholding_rate),
    }


class OptionsView(APIView):
    get_permissions = perms()

    def get(self, request):
        from branch.models import Branch
        from tenant_accounts.models.tenant_user import TenantUser
        taken = Employee.objects.exclude(staff__isnull=True).values_list("staff_id", flat=True)
        staff = (TenantUser.objects.filter(is_active=True).exclude(role__in=["member", "investor"])
                 .exclude(pk__in=taken).order_by("first_name"))
        return Response({
            "staff": [{"id": s.pk, "name": f"{s.first_name} {s.last_name}".strip(), "code": s.staff_id,
                       "role": s.get_role_display(), "phone": s.phone_number, "email": s.email or ""} for s in staff],
            "branches": [{"id": b.pk, "name": b.name} for b in Branch.objects.filter(is_active=True).order_by("name")],
            "employment_types": [{"value": v, "label": l, "defaults": statutory_defaults(v)}
                                 for v, l in EmploymentType.choices],
            "earning_categories": [{"value": c, "label": PayItem.Category(c).label} for c in PayItem.EARNING_CATEGORIES],
            "deduction_categories": [{"value": c, "label": PayItem.Category(c).label}
                                     for c in PayItem.DEDUCTION_CATEGORIES],
            "rates": rates_summary(date.today().replace(day=1)),
            **country_info(),
        })


# ─── Statutory deductions (outside Kenya) ────────────────────────────────────

def _custom_allowed():
    if kenya_rules():
        return _err("In Kenya, PAYE, NSSF, SHIF and the housing levy are worked out for you.")
    return None


class StatutoryListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        return Response(StatutoryDeductionSerializer(StatutoryDeduction.objects.all(), many=True).data)

    def post(self, request):
        if (blocked := _custom_allowed()) is not None:
            return blocked
        ser = StatutoryDeductionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if "position" not in request.data:
            last = StatutoryDeduction.objects.order_by("-position").values_list("position", flat=True).first()
            ser.validated_data["position"] = (last or 0) + 1
        row = ser.save()
        _log("payroll_statutory_add", f"Added the statutory deduction {row.name}", "StatutoryDeduction", row.pk, row.name)
        return Response(StatutoryDeductionSerializer(row).data, status=status.HTTP_201_CREATED)


class StatutoryDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def patch(self, request, pk):
        row = StatutoryDeduction.objects.filter(pk=pk).first()
        if row is None:
            return _err("Not found.", 404)
        ser = StatutoryDeductionSerializer(row, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        row = ser.save()
        _log("payroll_statutory_edit", f"Changed the statutory deduction {row.name}", "StatutoryDeduction", row.pk, row.name)
        return Response(StatutoryDeductionSerializer(row).data)

    def delete(self, request, pk):
        row = StatutoryDeduction.objects.filter(pk=pk).first()
        if row is None:
            return _err("Not found.", 404)
        # Past payslips keep their own copy of each line, so deleting changes nothing already worked out.
        name = row.name
        row.delete()
        _log("payroll_statutory_delete", f"Removed the statutory deduction {name}", "StatutoryDeduction", pk, name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class StatutoryDefaultsView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request):
        if (blocked := _custom_allowed()) is not None:
            return blocked
        code = payroll_country()
        if code not in PRESETS:
            return _err("There are no defaults for your country yet. Add your deductions by hand.")
        if StatutoryDeduction.objects.filter(preset=code).exists():
            return _err("Your country's defaults are already loaded. Edit them below.")
        rows = load_preset(code)
        _log("payroll_statutory_defaults", f"Loaded the {code} statutory deduction defaults",
             "StatutoryDeduction", rows[0].pk if rows else 0)
        return Response(StatutoryDeductionSerializer(StatutoryDeduction.objects.all(), many=True).data,
                        status=status.HTTP_201_CREATED)


# ─── Employees ───────────────────────────────────────────────────────────────

class EmployeeListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        qs = Employee.objects.select_related("branch", "staff", "member__tenant_user")
        p = request.query_params
        if p.get("status") in Employee.Status.values:
            qs = qs.filter(status=p["status"])
        if p.get("q"):
            term = p["q"].strip()
            qs = qs.filter(Q(first_name__icontains=term) | Q(last_name__icontains=term) |
                           Q(employee_no__icontains=term) | Q(kra_pin__icontains=term) |
                           Q(national_id__icontains=term) | Q(job_title__icontains=term))
        return Response(EmployeeSerializer(qs, many=True).data)

    def post(self, request):
        ser = EmployeeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        e = ser.save(created_by=request.user)
        _log("employee_add", f"Added {e.full_name} to the payroll (basic KSh {e.basic_salary:,.2f})",
             "Employee", e.pk, e.full_name)
        return Response(EmployeeSerializer(e).data, status=status.HTTP_201_CREATED)


class EmployeeDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def _get(self, pk):
        return Employee.objects.select_related("branch", "staff", "member__tenant_user").filter(pk=pk).first()

    def get(self, request, pk):
        e = self._get(pk)
        if e is None:
            return _err("Employee not found.", 404)
        return Response(EmployeeSerializer(e).data)

    def patch(self, request, pk):
        e = self._get(pk)
        if e is None:
            return _err("Employee not found.", 404)
        before = {"basic_salary": e.basic_salary, **{k: getattr(e, k) for k in (
            "apply_paye", "apply_nssf", "apply_shif", "apply_housing_levy", "apply_withholding")}}
        ser = EmployeeSerializer(e, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        e = ser.save()
        changes = {k: [str(v), str(getattr(e, k))] for k, v in before.items() if getattr(e, k) != v}
        if changes:
            from tenantaudit.activity import log_event
            log_event("staff", "employee_pay_change", f"Changed pay settings for {e.full_name}",
                      object_type="Employee", object_id=e.pk, object_label=e.full_name, changes=changes)
        return Response(EmployeeSerializer(e).data)

    def delete(self, request, pk):
        e = self._get(pk)
        if e is None:
            return _err("Employee not found.", 404)
        if e.payslips.exists():
            return _err("They already have payslips, so they can't be deleted. Mark them as left instead.")
        name = e.full_name
        e.delete()
        _log("employee_delete", f"Removed {name} from the payroll", "Employee", pk, name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EmployeeExitView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request, pk):
        e = Employee.objects.filter(pk=pk).first()
        if e is None:
            return _err("Employee not found.", 404)
        if request.data.get("undo"):
            e.status, e.date_left = Employee.Status.ACTIVE, None
            e.save(update_fields=["status", "date_left", "updated_at"])
            _log("employee_return", f"Put {e.full_name} back on the payroll", "Employee", e.pk, e.full_name)
            return Response(EmployeeSerializer(e).data)
        try:
            left = date.fromisoformat(request.data.get("date_left") or "")
        except ValueError:
            return _err("Enter the date they left (YYYY-MM-DD).")
        if left < e.date_joined:
            return _err("That's before they joined.")
        e.status, e.date_left = Employee.Status.EXITED, left
        e.save(update_fields=["status", "date_left", "updated_at"])
        _log("employee_exit", f"Marked {e.full_name} as left on {left:%d %b %Y}", "Employee", e.pk, e.full_name)
        return Response(EmployeeSerializer(e).data)


class EmployeeLoansView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        from loans.models.loan_application import LoanApplication
        e = Employee.objects.filter(pk=pk).first()
        if e is None:
            return _err("Employee not found.", 404)
        if not e.member_id:
            return Response([])
        loans = (LoanApplication.objects.filter(applicant_id=e.member_id, loan_status__in=["Disbursed", "Active"])
                 .select_related("loan_product").order_by("-id"))
        return Response([{
            "id": l.pk, "ref": l.application_ref, "product": l.loan_product.name if l.loan_product_id else "",
            "outstanding": str(l.outstanding_balance), "status": l.get_loan_status_display(),
        } for l in loans])


class PayItemListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request, pk):
        items = PayItem.objects.filter(employee_id=pk).select_related("loan")
        return Response(PayItemSerializer(items, many=True).data)

    def post(self, request, pk):
        e = Employee.objects.filter(pk=pk).first()
        if e is None:
            return _err("Employee not found.", 404)
        ser = PayItemSerializer(data=request.data, context={"employee": e})
        ser.is_valid(raise_exception=True)
        item = ser.save(employee=e, created_by=request.user)
        _log("payitem_add", f"Added {item.get_kind_display().lower()} '{item.name}' "
                            f"(KSh {item.amount:,.2f}) for {e.full_name}", "Employee", e.pk, e.full_name)
        return Response(PayItemSerializer(item).data, status=status.HTTP_201_CREATED)


class PayItemDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def patch(self, request, pk):
        item = PayItem.objects.select_related("employee").filter(pk=pk).first()
        if item is None:
            return _err("Item not found.", 404)
        ser = PayItemSerializer(item, data=request.data, partial=True, context={"employee": item.employee})
        ser.is_valid(raise_exception=True)
        item = ser.save()
        return Response(PayItemSerializer(item).data)

    def delete(self, request, pk):
        item = PayItem.objects.select_related("employee").filter(pk=pk).first()
        if item is None:
            return _err("Item not found.", 404)
        # Paid payslips keep their own copy, so removing an item never changes history.
        _log("payitem_delete", f"Removed '{item.name}' from {item.employee.full_name}'s pay",
             "Employee", item.employee_id, item.employee.full_name)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EmployeePayslipsView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        slips = (Payslip.objects.filter(employee_id=pk).exclude(run__status=PayrollRun.Status.CANCELLED)
                 .select_related("run", "employee__staff").order_by("-run__period"))
        return Response(PayslipSerializer(slips, many=True).data)


def _year(request):
    try:
        return int(request.query_params.get("year") or date.today().year)
    except ValueError:
        return date.today().year


class EmployeeP9View(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        from payroll.services.documents import p9_pdf
        if not kenya_rules():
            return _err(KENYA_ONLY, 404)
        e = Employee.objects.filter(pk=pk).first()
        if e is None:
            return _err("Employee not found.", 404)
        year = _year(request)
        return _pdf(p9_pdf(e, year), f"P9-{year}-{e.employee_no}.pdf")


# ─── Payrolls ────────────────────────────────────────────────────────────────

def run_detail(run):
    data = PayrollRunSerializer(run).data
    slips = run.payslips.select_related("employee__staff")
    data["payslips"] = PayslipSerializer(slips, many=True).data
    data["problems"] = blocking_problems(run)
    data["warning_count"] = sum(1 for p in slips if p.warnings)
    stale = False
    if run.status == PayrollRun.Status.DRAFT and run.calculated_at:
        last = max(filter(None, [
            Employee.objects.aggregate(m=Max("updated_at"))["m"],
            PayItem.objects.aggregate(m=Max("updated_at"))["m"],
        ]), default=None)
        stale = bool(last and last > run.calculated_at)
    data["stale"] = stale
    data["rates"] = rates_summary(run.period)
    data["kenya_rules"] = kenya_rules()
    return data


class RunListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        runs = PayrollRun.objects.select_related("created_by__tenant_profile", "approved_by__tenant_profile",
                                                 "paid_by__tenant_profile")
        if request.query_params.get("include_cancelled") != "1":
            runs = runs.exclude(status=PayrollRun.Status.CANCELLED)
        return Response(PayrollRunSerializer(runs[:60], many=True).data)

    def post(self, request):
        ser = RunCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            run = PayrollService.create(ser.validated_data["period"], request.user)
        except PayrollError as exc:
            return _err(exc)
        return Response(run_detail(run), status=status.HTTP_201_CREATED)


def _run(pk):
    return PayrollRun.objects.filter(pk=pk).first()


class RunDetailView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        run = _run(pk)
        if run is None:
            return _err("Payroll not found.", 404)
        return Response(run_detail(run))


class RunActionView(APIView):
    """POST runs/<id>/<action>/"""
    ACTIONS = {"calculate": "change", "cancel": "change", "approve": "approve", "reopen": "approve",
               "pay": "pay", "email": "pay"}

    def get_permissions(self):
        action = self.ACTIONS.get(self.kwargs.get("action"), "change")
        return [IsAuthenticated(), PayrollEnabled(), can("payroll", action)()]

    def post(self, request, pk, action):
        run = _run(pk)
        if run is None:
            return _err("Payroll not found.", 404)
        extra = {}
        try:
            if action == "calculate":
                run = PayrollService.calculate(run)
            elif action == "approve":
                run = PayrollService.approve(run, request.user)
            elif action == "reopen":
                run = PayrollService.reopen(run, request.user)
            elif action == "cancel":
                run = PayrollService.cancel(run, request.user)
            elif action == "pay":
                ser = MarkPaidSerializer(data=request.data)
                ser.is_valid(raise_exception=True)
                d = ser.validated_data
                run, problems = PayrollService.mark_paid(
                    run, request.user, pay_date=d.get("pay_date"), paid_from=d.get("paid_from"),
                    reference=d.get("reference", ""), send_emails=d.get("send_emails"),
                )
                extra["loan_problems"] = problems
            elif action == "email":
                if run.status != PayrollRun.Status.PAID:
                    return _err("Payslips are emailed once the payroll is paid.")
                from payroll.tasks import email_payslips
                email_payslips.delay(connection.schema_name, run.pk)
                extra["queued"] = True
            else:
                return _err("Unknown action.", 404)
        except PayrollError as exc:
            return _err(exc)
        run.refresh_from_db()
        return Response({**run_detail(run), **extra})


class RunExportView(APIView):
    get_permissions = perms()

    def get(self, request, pk, key):
        from payroll.services.exports import EXPORTS, KENYA_EXPORTS, to_csv
        run = _run(pk)
        if run is None:
            return _err("Payroll not found.", 404)
        if key not in EXPORTS:
            return _err("Unknown export.", 404)
        if key in KENYA_EXPORTS and not kenya_rules():
            return _err(KENYA_ONLY, 404)
        filename, header, rows = EXPORTS[key](run)
        from tenantaudit.activity import log_event
        log_event("export", "payroll_export", f"Downloaded the {run.period:%B %Y} payroll {key} file",
                  object_type="PayrollRun", object_id=run.pk)
        resp = HttpResponse(to_csv(header, rows), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp


class PayslipPdfView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        from payroll.services.documents import payslip_pdf
        p = Payslip.objects.select_related("run", "employee").filter(pk=pk).first()
        if p is None:
            return _err("Payslip not found.", 404)
        return _pdf(payslip_pdf(p), f"payslip-{p.run.period:%Y-%m}-{p.employee_no}.pdf")


class SettingsView(APIView):
    get_permissions = perms(PUT="change", PATCH="change")

    def get(self, request):
        return Response(PayrollSettingsSerializer(PayrollSettings.get()).data)

    def put(self, request):
        ser = PayrollSettingsSerializer(PayrollSettings.get(), data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        _log("payroll_settings", "Changed payroll settings", "PayrollSettings", 1)
        return Response(ser.data)

    patch = put


# ─── The employee's own ──────────────────────────────────────────────────────

class _Mine(APIView):
    permission_classes = [IsAuthenticated, PayrollEnabled]

    def employee(self, request):
        tp = getattr(request.user, "tenant_profile", None)
        return Employee.objects.filter(staff=tp).first() if tp else None


class MyPayslipsView(_Mine):

    def get(self, request):
        e = self.employee(request)
        if e is None:
            return Response({"on_payroll": False, "payslips": []})
        slips = (Payslip.objects.filter(employee=e, run__status=PayrollRun.Status.PAID)
                 .select_related("run").order_by("-run__period"))
        years = sorted({p.run.period.year for p in slips}, reverse=True)
        return Response({"on_payroll": True, "employee_no": e.employee_no, "name": e.full_name,
                         "years": years, "payslips": OwnPayslipSerializer(slips, many=True).data})


class MyPayslipPdfView(_Mine):

    def get(self, request, pk):
        from payroll.services.documents import payslip_pdf
        e = self.employee(request)
        p = Payslip.objects.select_related("run", "employee").filter(
            pk=pk, employee=e, run__status=PayrollRun.Status.PAID).first() if e else None
        if p is None:
            return _err("Payslip not found.", 404)
        return _pdf(payslip_pdf(p), f"payslip-{p.run.period:%Y-%m}.pdf")


class MyP9View(_Mine):

    def get(self, request):
        from payroll.services.documents import p9_pdf
        if not kenya_rules():
            return _err(KENYA_ONLY, 404)
        e = self.employee(request)
        if e is None:
            return _err("You're not on the payroll.", 404)
        year = _year(request)
        return _pdf(p9_pdf(e, year), f"P9-{year}.pdf")
