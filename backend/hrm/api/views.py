"""
/api/v1/hrm/   HR on top of the payroll's employees (needs the "payroll" feature).

  Staff with hrm.view (read) / hrm.change (edit) / hrm.approve_leave
    GET               summary/                       on leave today, waiting requests, expiring documents
    GET               options/                       leave types, employees, choices, review criteria
    GET/PUT           settings/
    GET               departments/                   the department list, for any signed-in staff (Staff and
                                                     Payroll forms); edited in settings/
    GET/POST          leave-types/                   POST load-defaults/ for the Uganda set
    PATCH/DELETE      leave-types/<id>/
    GET/POST          holidays/?year=                POST holidays/load-fixed/ {year}
    DELETE            holidays/<id>/
    GET               leave/?status=&employee=&year=&from=&to=
    POST              leave/                         {employee, …} entered by an approver: approved at once
    POST              leave/<id>/approve|reject|cancel/   {note}
    GET               leave/preview/?start=&end=&half_day=    leave days in a range (any staff)
    GET               employees/<id>/leave/?year=    balances + requests
    GET/POST          employees/<id>/adjustments/
    DELETE            adjustments/<id>/
    GET/POST          employees/<id>/documents/      multipart (file)
    PATCH/DELETE      documents/<id>/
    GET               documents/expiring/?days=30
    GET/POST          employees/<id>/reviews/
    GET/PATCH/DELETE  reviews/<id>/                  drafts only for PATCH/DELETE
    POST              reviews/<id>/complete/
    GET/POST          employees/<id>/disciplinary/
    PATCH/DELETE      disciplinary/<id>/

  The signed-in staff member's own (anyone on the payroll)
    GET               me/?year=                      their balances, requests and completed reviews
    POST              me/leave/                      request leave
    POST              me/leave/<id>/cancel/
    POST              me/reviews/<id>/comment/       {employee_comment}
"""
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from hrm import services as svc
from hrm.api.serializers import (
    DisciplinaryRecordSerializer, EmployeeDocumentSerializer, HRSettingsSerializer, LeaveAdjustmentSerializer,
    LeaveInputSerializer, LeaveRequestSerializer, LeaveTypeSerializer, PerformanceReviewSerializer,
    PublicHolidaySerializer,
)
from hrm.models import (
    DisciplinaryRecord, EmployeeDocument, HRSettings, LeaveAdjustment, LeaveRequest, LeaveType, PerformanceReview,
    PublicHoliday, default_departments,
)
from lendpoint.common.permissions.base import HasTenantProfile
from lendpoint.common.permissions.base import IsAuthenticated as StaffIsAuthenticated
from payroll.api.views import PayrollEnabled
from payroll.models import Employee
from tenant_accounts.permissions.base import can


def perms(GET="view", POST=None, PATCH=None, PUT=None, DELETE=None):
    table = {"GET": GET, "POST": POST, "PATCH": PATCH, "PUT": PUT, "DELETE": DELETE}

    def get_permissions(self):
        method = "GET" if self.request.method in ("HEAD", "OPTIONS") else self.request.method
        return [IsAuthenticated(), PayrollEnabled(), can("hrm", table.get(method) or "view")()]
    return get_permissions


def _err(msg, code=400):
    return Response({"detail": str(msg)}, status=code)


def _log(action, summary, obj_type, obj_id, label=""):
    from tenantaudit.activity import log_event
    log_event("staff", action, summary, object_type=obj_type, object_id=obj_id, object_label=label)


def _employee(pk):
    return Employee.objects.filter(pk=pk).first()


def _year(request):
    try:
        return int(request.query_params.get("year") or timezone.localdate().year)
    except ValueError:
        return timezone.localdate().year


def _date(value):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


LEAVE_QS = LeaveRequest.objects.select_related("employee", "leave_type", "requested_by", "decided_by")


# ─── Overview ────────────────────────────────────────────────────────────────

class SummaryView(APIView):
    get_permissions = perms()

    def get(self, request):
        today = timezone.localdate()
        away = svc.on_leave(today)
        return Response({
            "today": today,
            "headcount": Employee.objects.filter(status="active").count(),
            "on_leave_today": LeaveRequestSerializer(away, many=True).data,
            "pending_leave": LeaveRequest.objects.filter(status="pending").count(),
            "upcoming_leave": LeaveRequestSerializer(
                LEAVE_QS.filter(status="approved", start_date__gt=today,
                                start_date__lte=today + timedelta(days=14)).order_by("start_date")[:20],
                many=True).data,
            "expiring_documents": EmployeeDocumentSerializer(svc.expiring_documents(today)[:20], many=True).data,
            "open_disciplinary": DisciplinaryRecord.objects.filter(status="open").count(),
            "draft_reviews": PerformanceReview.objects.filter(status="draft").count(),
        })


class OptionsView(APIView):
    get_permissions = perms()

    def get(self, request):
        s = HRSettings.get()
        return Response({
            "leave_types": LeaveTypeSerializer(LeaveType.objects.all(), many=True).data,
            "employees": [{"id": e.pk, "name": e.full_name, "employee_no": e.employee_no, "department": e.department}
                          for e in Employee.objects.filter(status="active")],
            "document_categories": [{"value": v, "label": l} for v, l in EmployeeDocument.Category.choices],
            "disciplinary_kinds": [{"value": v, "label": l} for v, l in DisciplinaryRecord.Kind.choices],
            "rating_labels": PerformanceReview.RATING_LABELS,
            "review_criteria": s.review_criteria or HRSettings.DEFAULT_CRITERIA,
            "settings": HRSettingsSerializer(s).data,
        })


class SettingsView(APIView):
    get_permissions = perms(PUT="change")

    def get(self, request):
        return Response(HRSettingsSerializer(HRSettings.get()).data)

    def put(self, request):
        ser = HRSettingsSerializer(HRSettings.get(), data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        _log("hr_settings", "Changed the HR settings", "HRSettings", 1)
        return Response(ser.data)


class DepartmentsView(APIView):
    """The department names for the Staff and Employee forms. Any staff member may read them,
    whether or not payroll is on: the Staff form uses them too."""
    permission_classes = [StaffIsAuthenticated, HasTenantProfile]

    def get(self, request):
        return Response({"departments": HRSettings.get().departments or default_departments()})


# ─── Leave types & holidays ──────────────────────────────────────────────────

class LeaveTypeListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        return Response(LeaveTypeSerializer(LeaveType.objects.all(), many=True).data)

    def post(self, request):
        ser = LeaveTypeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        t = ser.save()
        _log("leave_type_add", f"Added the leave type {t.name}", "LeaveType", t.pk, t.name)
        return Response(LeaveTypeSerializer(t).data, status=status.HTTP_201_CREATED)


class LeaveTypeDefaultsView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request):
        n = svc.load_default_leave_types()
        _log("leave_type_defaults", f"Loaded {n} standard leave types", "LeaveType", 0)
        return Response(LeaveTypeSerializer(LeaveType.objects.all(), many=True).data, status=status.HTTP_201_CREATED)


class LeaveTypeDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def patch(self, request, pk):
        t = LeaveType.objects.filter(pk=pk).first()
        if t is None:
            return _err("Not found.", 404)
        ser = LeaveTypeSerializer(t, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        t = ser.save()
        _log("leave_type_edit", f"Changed the leave type {t.name}", "LeaveType", t.pk, t.name)
        return Response(LeaveTypeSerializer(t).data)

    def delete(self, request, pk):
        t = LeaveType.objects.filter(pk=pk).first()
        if t is None:
            return _err("Not found.", 404)
        if t.requests.exists():
            return _err("Leave has been taken of this type. Switch it off instead.")
        name = t.name
        t.delete()
        _log("leave_type_delete", f"Removed the leave type {name}", "LeaveType", pk, name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class HolidayListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        return Response(PublicHolidaySerializer(PublicHoliday.objects.filter(date__year=_year(request)), many=True).data)

    def post(self, request):
        ser = PublicHolidaySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        h = ser.save()
        _log("holiday_add", f"Added the public holiday {h.name} on {h.date}", "PublicHoliday", h.pk, h.name)
        return Response(PublicHolidaySerializer(h).data, status=status.HTTP_201_CREATED)


class HolidayFixedView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request):
        try:
            year = int(request.data.get("year") or timezone.localdate().year)
        except (TypeError, ValueError):
            return _err("Give a year.")
        n = svc.load_fixed_holidays(year)
        _log("holiday_defaults", f"Loaded {n} public holidays for {year}", "PublicHoliday", 0)
        return Response(PublicHolidaySerializer(PublicHoliday.objects.filter(date__year=year), many=True).data,
                        status=status.HTTP_201_CREATED)


class HolidayDetailView(APIView):
    get_permissions = perms(DELETE="change")

    def delete(self, request, pk):
        h = PublicHoliday.objects.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        h.delete()
        _log("holiday_delete", f"Removed the public holiday {h.name} on {h.date}", "PublicHoliday", pk, h.name)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Leave ───────────────────────────────────────────────────────────────────

class LeaveListView(APIView):
    get_permissions = perms(POST="approve_leave")

    def get(self, request):
        qs, p = LEAVE_QS, request.query_params
        if p.get("status") in LeaveRequest.Status.values:
            qs = qs.filter(status=p["status"])
        if p.get("employee"):
            qs = qs.filter(employee_id=p["employee"])
        if p.get("year"):
            qs = qs.filter(start_date__year=_year(request))
        start, end = _date(p.get("from")), _date(p.get("to"))
        if start and end:
            qs = qs.filter(start_date__lte=end, end_date__gte=start)
        if p.get("status") == "pending":
            qs = qs.order_by("start_date")
        return Response(LeaveRequestSerializer(qs[:500], many=True).data)

    def post(self, request):
        e = _employee(request.data.get("employee"))
        if e is None:
            return _err("Pick the employee.")
        ser = LeaveInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            req = svc.request_leave(e, d["leave_type"], d["start_date"], d["end_date"], half_day=d["half_day"],
                                    reason=d["reason"], handover_note=d["handover_note"], by=request.user,
                                    approve=True)
        except svc.LeaveError as exc:
            return _err(exc)
        _log("leave_add", f"Recorded {req.days} day(s) of {req.leave_type.name.lower()} for {e.full_name}",
             "LeaveRequest", req.pk, e.full_name)
        return Response(LeaveRequestSerializer(LEAVE_QS.get(pk=req.pk)).data, status=status.HTTP_201_CREATED)


class LeaveActionView(APIView):
    get_permissions = perms(POST="approve_leave")

    def post(self, request, pk, action):
        req = LeaveRequest.objects.filter(pk=pk).select_related("employee", "leave_type").first()
        if req is None:
            return _err("Not found.", 404)
        note = (request.data.get("note") or "").strip()
        try:
            if action in ("approve", "reject"):
                if action == "reject" and not note:
                    return _err("Say why it's rejected: the employee sees it.")
                svc.decide(req, approve=action == "approve", by=request.user, note=note)
            elif action == "cancel":
                svc.cancel(req, by=request.user, note=note)
            else:
                return _err("Unknown action.", 404)
        except svc.LeaveError as exc:
            return _err(exc)
        word = {"approve": "Approved", "reject": "Rejected", "cancel": "Cancelled"}[action]
        _log(f"leave_{action}", f"{word} {req.employee.full_name}'s {req.leave_type.name.lower()} "
                                f"({req.start_date} to {req.end_date})", "LeaveRequest", req.pk, req.employee.full_name)
        _notify_decision(req.pk)
        return Response(LeaveRequestSerializer(LEAVE_QS.get(pk=pk)).data)


def _notify_decision(pk):
    """Tell the employee by email when their request is decided. Best-effort."""
    req = LEAVE_QS.filter(pk=pk).first()
    if req is None or not req.employee.email or req.status == "pending":
        return
    try:
        from django.core.mail import send_mail
        verb = {"approved": "approved", "rejected": "not approved", "cancelled": "cancelled"}[req.status]
        body = (f"Hi {req.employee.first_name},\n\nYour {req.leave_type.name.lower()} from "
                f"{req.start_date:%d %b %Y} to {req.end_date:%d %b %Y} ({req.days} day(s)) has been {verb}.")
        if req.decision_note:
            body += f"\n\nNote: {req.decision_note}"
        send_mail(f"Leave {verb}", body, None, [req.employee.email], fail_silently=True)
    except Exception:
        pass


class LeavePreviewView(APIView):
    """Leave days in a date range. Any signed-in staff member (the request form uses it)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start, end = _date(request.query_params.get("start")), _date(request.query_params.get("end"))
        if not start or not end:
            return _err("Give start and end dates.")
        try:
            days = svc.leave_days(start, end, request.query_params.get("half_day") in ("1", "true"))
        except svc.LeaveError as exc:
            return _err(exc)
        holidays = PublicHoliday.objects.filter(date__gte=start, date__lte=end)
        return Response({"days": str(days), "holidays": PublicHolidaySerializer(holidays, many=True).data})


class EmployeeLeaveView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        e = _employee(pk)
        if e is None:
            return _err("Not found.", 404)
        year = _year(request)
        return Response({
            "year": year,
            "balances": svc.balances(e, year),
            "requests": LeaveRequestSerializer(LEAVE_QS.filter(employee=e, start_date__year=year), many=True).data,
            "adjustments": LeaveAdjustmentSerializer(
                e.leave_adjustments.filter(year=year).select_related("leave_type", "created_by"), many=True).data,
        })


class AdjustmentListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request, pk):
        qs = LeaveAdjustment.objects.filter(employee_id=pk).select_related("leave_type", "created_by")
        return Response(LeaveAdjustmentSerializer(qs, many=True).data)

    def post(self, request, pk):
        e = _employee(pk)
        if e is None:
            return _err("Not found.", 404)
        ser = LeaveAdjustmentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not ser.validated_data["leave_type"].has_balance:
            return _err("That leave type has no balance to adjust.")
        a = ser.save(employee=e, created_by=request.user)
        _log("leave_adjust", f"Adjusted {e.full_name}'s {a.leave_type.name.lower()} {a.year} by {a.days} day(s): {a.note}",
             "LeaveAdjustment", a.pk, e.full_name)
        return Response(LeaveAdjustmentSerializer(a).data, status=status.HTTP_201_CREATED)


class AdjustmentDetailView(APIView):
    get_permissions = perms(DELETE="change")

    def delete(self, request, pk):
        a = LeaveAdjustment.objects.filter(pk=pk).select_related("employee", "leave_type").first()
        if a is None:
            return _err("Not found.", 404)
        a.delete()
        _log("leave_adjust_delete", f"Removed a {a.days}-day adjustment to {a.employee.full_name}'s "
                                    f"{a.leave_type.name.lower()} {a.year}", "LeaveAdjustment", pk, a.employee.full_name)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Documents ───────────────────────────────────────────────────────────────

class DocumentListView(APIView):
    get_permissions = perms(POST="change")
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, pk):
        qs = EmployeeDocument.objects.filter(employee_id=pk).select_related("employee", "uploaded_by")
        return Response(EmployeeDocumentSerializer(qs, many=True).data)

    def post(self, request, pk):
        e = _employee(pk)
        if e is None:
            return _err("Not found.", 404)
        ser = EmployeeDocumentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not ser.validated_data.get("file"):
            return _err("Choose a file.")
        doc = ser.save(employee=e, uploaded_by=request.user)
        _log("hr_document_add", f"Uploaded {doc.title} for {e.full_name}", "EmployeeDocument", doc.pk, e.full_name)
        return Response(EmployeeDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request, pk):
        doc = EmployeeDocument.objects.filter(pk=pk).select_related("employee").first()
        if doc is None:
            return _err("Not found.", 404)
        ser = EmployeeDocumentSerializer(doc, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        doc = ser.save()
        _log("hr_document_edit", f"Changed {doc.title} for {doc.employee.full_name}", "EmployeeDocument", doc.pk,
             doc.employee.full_name)
        return Response(EmployeeDocumentSerializer(doc).data)

    def delete(self, request, pk):
        doc = EmployeeDocument.objects.filter(pk=pk).select_related("employee").first()
        if doc is None:
            return _err("Not found.", 404)
        title, who = doc.title, doc.employee.full_name
        try:
            doc.file.delete(save=False)
        except Exception:
            pass
        doc.delete()
        _log("hr_document_delete", f"Deleted {title} for {who}", "EmployeeDocument", pk, who)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExpiringDocumentsView(APIView):
    get_permissions = perms()

    def get(self, request):
        try:
            days = min(365, max(1, int(request.query_params.get("days") or 30)))
        except ValueError:
            days = 30
        return Response(EmployeeDocumentSerializer(svc.expiring_documents(within_days=days), many=True).data)


# ─── Performance reviews ─────────────────────────────────────────────────────

REVIEW_QS = PerformanceReview.objects.select_related("employee", "reviewer")


class ReviewListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request, pk=None):
        qs = REVIEW_QS.filter(employee_id=pk) if pk else REVIEW_QS.all()
        if request.query_params.get("status") in PerformanceReview.Status.values:
            qs = qs.filter(status=request.query_params["status"])
        return Response(PerformanceReviewSerializer(qs[:500], many=True).data)

    def post(self, request, pk=None):
        e = _employee(pk or request.data.get("employee"))
        if e is None:
            return _err("Pick the employee.")
        data = {k: request.data.get(k) for k in request.data}
        if "scores" in request.data and not isinstance(data["scores"], list):
            data["scores"] = request.data.get("scores")
        if not data.get("scores"):
            data["scores"] = [{"criterion": c, "rating": None, "comment": ""}
                              for c in (HRSettings.get().review_criteria or HRSettings.DEFAULT_CRITERIA)]
        ser = PerformanceReviewSerializer(data=data)
        ser.is_valid(raise_exception=True)
        r = ser.save(employee=e, reviewer=request.user)
        _log("review_add", f"Started the review \"{r.title}\" for {e.full_name}", "PerformanceReview", r.pk, e.full_name)
        return Response(PerformanceReviewSerializer(r).data, status=status.HTTP_201_CREATED)


class ReviewDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def get(self, request, pk):
        r = REVIEW_QS.filter(pk=pk).first()
        return Response(PerformanceReviewSerializer(r).data) if r else _err("Not found.", 404)

    def patch(self, request, pk):
        r = REVIEW_QS.filter(pk=pk).first()
        if r is None:
            return _err("Not found.", 404)
        if r.status != "draft":
            return _err("This review is completed and can't be changed.")
        ser = PerformanceReviewSerializer(r, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        r = ser.save()
        r.overall_rating = r.average()
        r.save(update_fields=["overall_rating"])
        return Response(PerformanceReviewSerializer(r).data)

    def delete(self, request, pk):
        r = REVIEW_QS.filter(pk=pk).first()
        if r is None:
            return _err("Not found.", 404)
        if r.status != "draft":
            return _err("Completed reviews stay on the employee's file.")
        r.delete()
        _log("review_delete", f"Deleted the draft review \"{r.title}\" for {r.employee.full_name}",
             "PerformanceReview", pk, r.employee.full_name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReviewCompleteView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request, pk):
        r = REVIEW_QS.filter(pk=pk).first()
        if r is None:
            return _err("Not found.", 404)
        if r.status != "draft":
            return _err("Already completed.")
        missing = [s["criterion"] for s in r.scores if not s.get("rating")]
        if missing:
            return _err(f"Rate every item first: {', '.join(missing)}.")
        r.overall_rating = r.average()
        r.status, r.completed_at = PerformanceReview.Status.COMPLETED, timezone.now()
        r.save(update_fields=["overall_rating", "status", "completed_at"])
        _log("review_complete", f"Completed the review \"{r.title}\" for {r.employee.full_name} "
                                f"({r.overall_rating}/5)", "PerformanceReview", r.pk, r.employee.full_name)
        return Response(PerformanceReviewSerializer(r).data)


# ─── Disciplinary ────────────────────────────────────────────────────────────

DISC_QS = DisciplinaryRecord.objects.select_related("employee", "recorded_by")


class DisciplinaryListView(APIView):
    get_permissions = perms(POST="change")
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, pk=None):
        qs = DISC_QS.filter(employee_id=pk) if pk else DISC_QS.all()
        if request.query_params.get("status") in DisciplinaryRecord.Status.values:
            qs = qs.filter(status=request.query_params["status"])
        return Response(DisciplinaryRecordSerializer(qs[:500], many=True).data)

    def post(self, request, pk=None):
        e = _employee(pk or request.data.get("employee"))
        if e is None:
            return _err("Pick the employee.")
        ser = DisciplinaryRecordSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rec = ser.save(employee=e, recorded_by=request.user)
        _log("disciplinary_add", f"Recorded a {rec.get_kind_display().lower()} for {e.full_name}: {rec.subject}",
             "DisciplinaryRecord", rec.pk, e.full_name)
        return Response(DisciplinaryRecordSerializer(rec).data, status=status.HTTP_201_CREATED)


class DisciplinaryDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request, pk):
        rec = DISC_QS.filter(pk=pk).first()
        if rec is None:
            return _err("Not found.", 404)
        ser = DisciplinaryRecordSerializer(rec, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        rec = ser.save()
        _log("disciplinary_edit", f"Changed the disciplinary record \"{rec.subject}\" for {rec.employee.full_name}",
             "DisciplinaryRecord", rec.pk, rec.employee.full_name)
        return Response(DisciplinaryRecordSerializer(rec).data)

    def delete(self, request, pk):
        rec = DISC_QS.filter(pk=pk).first()
        if rec is None:
            return _err("Not found.", 404)
        rec.delete()
        _log("disciplinary_delete", f"Deleted the disciplinary record \"{rec.subject}\" for {rec.employee.full_name}",
             "DisciplinaryRecord", pk, rec.employee.full_name)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── My HR (self-service) ────────────────────────────────────────────────────

def _my_employee(request):
    tu = getattr(request.user, "tenant_profile", None)
    if tu is None:
        return None
    return Employee.objects.filter(staff=tu).first()


class MineBase(APIView):
    def get_permissions(self):
        return [IsAuthenticated(), PayrollEnabled()]


class MyHRView(MineBase):

    def get(self, request):
        e = _my_employee(request)
        if e is None:
            return Response({"on_payroll": False})
        year = _year(request)
        return Response({
            "on_payroll": True, "year": year,
            "employee": {"id": e.pk, "name": e.full_name, "employee_no": e.employee_no, "job_title": e.job_title,
                         "department": e.department, "date_joined": e.date_joined},
            "leave_types": [{"id": t.pk, "name": t.name, "has_balance": t.has_balance, "is_paid": t.is_paid}
                            for t in LeaveType.objects.filter(is_active=True)],
            "balances": svc.balances(e, year),
            "requests": LeaveRequestSerializer(LEAVE_QS.filter(employee=e).filter(
                Q(start_date__year=year) | Q(status="pending")), many=True).data,
            "reviews": PerformanceReviewSerializer(REVIEW_QS.filter(employee=e, status="completed"), many=True).data,
        })


class MyLeaveView(MineBase):

    def post(self, request):
        e = _my_employee(request)
        if e is None:
            return _err("You're not on the payroll, so there's no leave to request.", 403)
        ser = LeaveInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            req = svc.request_leave(e, d["leave_type"], d["start_date"], d["end_date"], half_day=d["half_day"],
                                    reason=d["reason"], handover_note=d["handover_note"], by=request.user)
        except svc.LeaveError as exc:
            return _err(exc)
        _log("leave_request", f"{e.full_name} asked for {req.days} day(s) of {req.leave_type.name.lower()}",
             "LeaveRequest", req.pk, e.full_name)
        return Response(LeaveRequestSerializer(LEAVE_QS.get(pk=req.pk)).data, status=status.HTTP_201_CREATED)


class MyLeaveCancelView(MineBase):

    def post(self, request, pk):
        e = _my_employee(request)
        req = LeaveRequest.objects.filter(pk=pk, employee=e).first() if e else None
        if req is None:
            return _err("Not found.", 404)
        try:
            svc.cancel(req, by=request.user, note="Cancelled by the employee")
        except svc.LeaveError as exc:
            return _err(exc)
        _log("leave_cancel", f"{e.full_name} cancelled their {req.leave_type.name.lower()}", "LeaveRequest", pk,
             e.full_name)
        return Response(LeaveRequestSerializer(LEAVE_QS.get(pk=pk)).data)


class MyReviewCommentView(MineBase):

    def post(self, request, pk):
        e = _my_employee(request)
        r = REVIEW_QS.filter(pk=pk, employee=e, status="completed").first() if e else None
        if r is None:
            return _err("Not found.", 404)
        r.employee_comment = str(request.data.get("employee_comment") or "")[:4000]
        r.save(update_fields=["employee_comment", "updated_at"])
        return Response(PerformanceReviewSerializer(r).data)
