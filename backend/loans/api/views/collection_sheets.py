from django.db import connection
from django.http import Http404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile, IsStaff, requires_feature  # IsStaff re-exported: other views import it from here
from tenant_accounts.permissions.base import can
from lendpoint.common.scoping import scope_request
from loans.api.views.loan_reports import (
    _ExcelRenderer, _PDFRenderer, _date_str, _excel_response, _pdf_response,
)
from loans.services import collection_sheet_service as cs
from settings.utils import tenant_localdate




def _f(v):
    return float(v or 0)


# title, headers, row → table cells, numeric (1-based) cols, PDF widths (cm)
EXPORTS = {
    "daily": (
        "Daily Collection Sheet",
        ["Client", "Phone", "Loan Ref", "Officer", "Due Today", "Arrears", "To Collect",
         "Outstanding", "Collected", "Signature"],
        lambda r: [r["member_name"], r["phone"], r["application_ref"], r["officer_name"],
                   _f(r["due_today"]), _f(r["arrears"]), _f(r["to_collect"]),
                   _f(r["outstanding_balance"]), "", ""],
        {5, 6, 7, 8},
        [4.2, 2.8, 2.4, 3.2, 2.3, 2.3, 2.4, 2.5, 2.4, 3.2],
    ),
    "missed": (
        "Missed Repayment Sheet",
        ["Client", "Phone", "Loan Ref", "Officer", "Missed", "Missed Amount", "Oldest Missed",
         "Days Late", "Next Due", "Last Payment", "Outstanding"],
        lambda r: [r["member_name"], r["phone"], r["application_ref"], r["officer_name"],
                   r["missed_count"], _f(r["missed_amount"]), _date_str(r["oldest_missed_date"]),
                   r["days_late"], _date_str(r["next_due_date"]), _date_str(r["last_payment_date"]),
                   _f(r["outstanding_balance"])],
        {5, 6, 8, 11},
        None,
    ),
    "past_maturity": (
        "Past Maturity Loans",
        ["Client", "Phone", "Loan Ref", "Officer", "Product", "Principal", "Maturity Date",
         "Days Past", "Penalty", "Last Payment", "Outstanding"],
        lambda r: [r["member_name"], r["phone"], r["application_ref"], r["officer_name"],
                   r["loan_product_name"], _f(r["principal_amount"]), _date_str(r["maturity_date"]),
                   r["days_past_maturity"], _f(r["loan_penalty"]), _date_str(r["last_payment_date"]),
                   _f(r["outstanding_balance"])],
        {6, 8, 9, 11},
        None,
    ),
    "due_date": (
        "Loans by Due Date",
        ["Client", "Phone", "Loan Ref", "Officer", "Due Date", "Principal", "Total Repayable",
         "Paid", "Balance", "Last Payment", "Collected", "Signature"],
        lambda r: [r["member_name"], r["phone"], r["application_ref"], r["officer_name"],
                   _date_str(r["maturity_date"]), _f(r["principal_amount"]), _f(r["total_repayable"]),
                   _f(r["amount_paid"]), _f(r["outstanding_balance"]), _date_str(r["last_payment_date"]), "", ""],
        {6, 7, 8, 9},
        [4.0, 2.6, 2.2, 3.0, 2.3, 2.3, 2.5, 2.2, 2.4, 2.3, 2.2, 2.8],
    ),
}


def own_loans_only(request) -> bool:
    """Settings → "Credit admins collect only their own loans" applies to this person."""
    from settings.models.governance_settings import GovernanceSettings
    me = getattr(request.user, "tenant_profile", None)
    if me is None or me.role != "credit_admin" or me.has_module_perm("collection_sheets", "view_all"):
        return False
    gov = GovernanceSettings.objects.first()
    return bool(gov and gov.credit_admins_own_collection_sheet)


def _sheet_loans(request):
    """The open loans this person may collect on — the sheets and their reminders."""
    qs = scope_request(cs.open_loans(), request)
    if own_loans_only(request):
        qs = qs.filter(assigned_officer=request.user.tenant_profile)
    return qs


def _scoped_loans(request):
    qs = _sheet_loans(request)
    officer_id = request.query_params.get("officer_id")
    if officer_id and officer_id.isdigit():
        qs = qs.filter(assigned_officer_id=int(officer_id))
    return qs


def _build(sheet, request, loans_qs):
    today = tenant_localdate()
    if sheet == "daily":
        on_date = parse_date(request.query_params.get("date") or "") or today
        include_arrears = request.query_params.get("include_arrears") in ("1", "true", "yes")
        return on_date, cs.daily_sheet(loans_qs, on_date, include_arrears)
    # ?from=YYYY-MM-DD&to=YYYY-MM-DD — instalments due / loans matured in that range.
    date_from = parse_date(request.query_params.get("from") or "")
    date_to = parse_date(request.query_params.get("to") or "")
    if sheet == "missed":
        return today, cs.missed_sheet(loans_qs, today, date_from, date_to)
    if sheet == "due_date":
        # No range = due today. Future dates are fine here — it's a look-ahead.
        if date_from is None and date_to is None:
            date_from = date_to = today
        return (date_from, date_to), cs.due_date_sheet(loans_qs, today, date_from, date_to)
    return today, cs.past_maturity_sheet(loans_qs, today, date_from, date_to)


class CollectionSheetView(APIView):
    """
    GET /api/v1/loans/collection-sheets/<daily|missed|past_maturity|due_date>/
        ?date=YYYY-MM-DD (daily only) &include_arrears=1 (daily only)
        &from=YYYY-MM-DD&to=YYYY-MM-DD (missed: due between; past_maturity: matured between;
                                        due_date: loan due date between, future allowed)
        &officer_id= &branch_id= &format=json|excel|pdf

    Loan officers only ever see their own assigned loans (scope_request).
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("collection_sheets", "view"), requires_feature("collection_sheets")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request, sheet):
        if sheet not in cs.SHEETS:
            raise Http404
        as_of, rows = _build(sheet, request, _scoped_loans(request))
        fmt = request.query_params.get("format", "json")
        if fmt in ("excel", "pdf"):
            title, headers, to_cells, numeric, widths = EXPORTS[sheet]
            table = [to_cells(r) for r in rows]
            if sheet == "due_date":
                start, end = as_of
                span = (f"{start.strftime('%d %b %Y') if start else 'Any date'} – "
                        f"{end.strftime('%d %b %Y') if end else 'any date'}")
                subtitle = f"Due {span} · {len(rows)} loans"
                filename = f"due_date_collection_sheet_{start.isoformat() if start else 'all'}"
            else:
                subtitle = f"{'For' if sheet == 'daily' else 'As at'} {as_of.strftime('%d %b %Y')} · {len(rows)} loans"
                filename = f"{sheet}_collection_sheet_{as_of.isoformat()}"
            if fmt == "excel":
                return _excel_response(title=title, subtitle=subtitle, headers=headers, rows=table,
                                       filename=filename, numeric_cols=numeric)
            return _pdf_response(title=title, subtitle=subtitle, headers=headers, rows=table,
                                 filename=filename, col_widths_cm=widths)
        if sheet == "due_date":
            as_of = tenant_localdate()
        return Response({"as_of": as_of, "count": len(rows), "rows": rows, "own_only": own_loans_only(request)})


class CollectionSheetReminderView(APIView):
    """
    POST /api/v1/loans/collection-sheets/<sheet>/send-sms/
        {"loan_ids": [...], "date": "YYYY-MM-DD" (daily only)}

    Queues one SMS/email per selected loan. Loan ids outside the caller's
    branch/officer scope are silently dropped.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("collection_sheets", "remind"), requires_feature("collection_sheets")]

    MAX_LOANS = 2000
    PREVIEW_SAMPLES = 3

    def get(self, request, sheet):
        """
        GET …/send-sms/?loan_ids=1,2,3&date=YYYY-MM-DD — what Send would do,
        before it does it: who gets a message, who can't be reached, and the
        exact text of the first few messages (rendered through the same
        templates and overrides the send uses).
        """
        if sheet not in cs.SHEETS:
            raise Http404
        ids = [int(i) for i in (request.query_params.get("loan_ids") or "").split(",") if i.strip().isdigit()]
        allowed = list(_sheet_loans(request).filter(id__in=ids).values_list("id", flat=True))
        on_date = parse_date(request.query_params.get("date") or "")

        from loans.tasks.collection_reminders import build_reminders
        from notifications.services.template_loader import load_notification_templates
        plan = build_reminders(connection.schema_name, sheet, allowed, on_date.isoformat() if on_date else None)
        samples = []
        for msg in plan["messages"][: self.PREVIEW_SAMPLES]:
            _, sms, _ = load_notification_templates(msg["event"], msg["context"])
            samples.append({"name": msg["name"], "phone": msg["phone"], "text": (sms or "").strip()})
        return Response({
            "count": len(plan["messages"]),
            "with_phone": sum(1 for m in plan["messages"] if m["phone"]),
            "email_only": sum(1 for m in plan["messages"] if not m["phone"] and m["email"]),
            "unreachable": plan["unreachable"],
            "payment_setup_missing": plan["payment_setup_missing"],
            "kind": ("Payment reminder" if sheet == "daily"
                     else "Payment reminder (overdue notice once past due)" if sheet == "due_date"
                     else "Overdue notice"),
            "samples": samples,
        })

    def post(self, request, sheet):
        if sheet not in cs.SHEETS:
            raise Http404
        ids = [int(i) for i in request.data.get("loan_ids", []) if str(i).isdigit()]
        if not ids:
            return Response({"detail": "Select at least one loan."}, status=status.HTTP_400_BAD_REQUEST)
        if len(ids) > self.MAX_LOANS:
            return Response({"detail": f"At most {self.MAX_LOANS} loans per send."},
                            status=status.HTTP_400_BAD_REQUEST)
        allowed = list(_sheet_loans(request).filter(id__in=ids).values_list("id", flat=True))
        if not allowed:
            return Response({"detail": "None of the selected loans are open loans you can access."},
                            status=status.HTTP_400_BAD_REQUEST)
        on_date = parse_date(request.data.get("date") or "")

        from loans.tasks.collection_reminders import send_collection_sheet_reminders_task
        send_collection_sheet_reminders_task.delay(
            tenant_schema=connection.schema_name, sheet=sheet, loan_ids=allowed,
            on_date=on_date.isoformat() if on_date else None,
        )
        return Response({"queued": len(allowed)}, status=status.HTTP_202_ACCEPTED)
