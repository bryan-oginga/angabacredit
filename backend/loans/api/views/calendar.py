from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date, parse_time
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from lendpoint.common.scoping import BRANCH_SCOPED_ROLES, GL_LOOKUPS, SCHEDULE_LOOKUPS, scope_request, scope_to_branch
from tenant_accounts.permissions.base import can
from loans.models.calendar_event import CalendarEvent
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from settings.utils import tenant_localdate

TYPES = ("disbursed", "expiring", "due", "payments", "events")
MAX_DAYS = 62
MAX_ITEMS_PER_TYPE = 1500
OPEN = [LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED]
EVENT_LOOKUPS = {"branch_lookup": "branch", "officer_lookup": None}


def _range(request):
    today = tenant_localdate()
    start = parse_date(request.query_params.get("start") or "") or today.replace(day=1)
    end = parse_date(request.query_params.get("end") or "") or start + timedelta(days=41)
    if end < start:
        start, end = end, start
    return start, min(end, start + timedelta(days=MAX_DAYS))


def _officer(qs, request, lookup):
    officer_id = request.query_params.get("officer_id")
    if officer_id and officer_id.isdigit():
        qs = qs.filter(**{lookup: int(officer_id)})
    return qs


class LoanCalendarView(APIView):
    """
    GET /api/v1/loans/calendar/?start=YYYY-MM-DD&end=YYYY-MM-DD
        &types=disbursed,expiring,due,payments,events &officer_id= &branch_id=

    Everything on the loan calendar for a date range (max 62 days), as one
    flat list: {type, date, title, amount, loan_id, ...}. Branch/officer
    scoped like every other staff view.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request):
        start, end = _range(request)
        wanted = set((request.query_params.get("types") or ",".join(TYPES)).split(",")) & set(TYPES)
        items, truncated = [], False

        def add(rows):
            nonlocal truncated
            if len(rows) > MAX_ITEMS_PER_TYPE:
                truncated = True
            items.extend(rows[:MAX_ITEMS_PER_TYPE])

        if "disbursed" in wanted:
            qs = _officer(scope_request(LoanApplication.objects.filter(
                disbursement_date__date__gte=start, disbursement_date__date__lte=end,
            ), request), request, "assigned_officer_id").select_related("applicant__tenant_user")
            add([{
                "type": "disbursed", "date": tenant_localdate(l.disbursement_date), "loan_id": l.id,
                "ref": l.application_ref, "title": l.applicant.full_name, "amount": l.principal_amount,
            } for l in qs.order_by("disbursement_date")[:MAX_ITEMS_PER_TYPE + 1]])

        if "expiring" in wanted:
            qs = _officer(scope_request(LoanApplication.objects.filter(
                loan_status__in=OPEN, due_date__gte=start, due_date__lte=end,
            ), request), request, "assigned_officer_id").select_related("applicant__tenant_user")
            if "due" in wanted:
                # A one-payment loan's last instalment is the loan's end: show it once (as due).
                from django.db.models import Exists, OuterRef
                qs = qs.exclude(Exists(LoanRepaymentSchedule.objects.filter(
                    loan_id=OuterRef("pk"), due_date=OuterRef("due_date"))))
            add([{
                "type": "expiring", "date": l.due_date, "loan_id": l.id,
                "ref": l.application_ref, "title": l.applicant.full_name, "amount": l.outstanding_balance,
            } for l in qs.order_by("due_date")[:MAX_ITEMS_PER_TYPE + 1]])

        if "due" in wanted:
            qs = _officer(scope_request(LoanRepaymentSchedule.objects.filter(
                due_date__gte=start, due_date__lte=end, loan__loan_status__in=OPEN,
            ), request, **SCHEDULE_LOOKUPS), request, "loan__assigned_officer_id").select_related(
                "loan__applicant__tenant_user",
            )
            add([{
                "type": "due", "date": s.due_date, "loan_id": s.loan_id, "ref": s.loan.application_ref,
                "title": s.loan.applicant.full_name, "amount": s.balance_remaining if not s.is_paid else s.total_due,
                "paid": s.is_paid,
            } for s in qs.order_by("due_date")[:MAX_ITEMS_PER_TYPE + 1]])

        if "payments" in wanted:
            qs = _officer(scope_request(GeneralLedger.objects.filter(
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
                transaction_date__date__gte=start, transaction_date__date__lte=end,
            ), request, **GL_LOOKUPS), request, "loan_application__assigned_officer_id").select_related(
                "member__tenant_user", "loan_application",
            )
            add([{
                "type": "payments", "date": tenant_localdate(e.transaction_date), "loan_id": e.loan_application_id,
                "ref": e.loan_application.application_ref if e.loan_application_id else e.reference,
                "title": e.member.full_name if e.member_id else "", "amount": e.amount,
            } for e in qs.order_by("transaction_date")[:MAX_ITEMS_PER_TYPE + 1]])

        if "events" in wanted:
            me = request.user.tenant_profile
            qs = scope_request(CalendarEvent.objects.filter(date__gte=start, date__lte=end), request, **EVENT_LOOKUPS)
            qs = _officer(qs, request, "created_by_id").select_related("loan", "created_by")
            add([{
                "type": "events", "id": ev.id, "date": ev.date, "time": ev.time, "title": ev.title,
                "notes": ev.notes, "loan_id": ev.loan_id, "ref": ev.loan.application_ref if ev.loan_id else "",
                "created_by": f"{ev.created_by.first_name} {ev.created_by.last_name}".strip() if ev.created_by_id else "",
                "can_delete": me.role == "business_admin" or ev.created_by_id == me.id,
            } for ev in qs[:MAX_ITEMS_PER_TYPE + 1]])

        return Response({"start": start, "end": end, "truncated": truncated, "items": items})


class CalendarEventCreateView(APIView):
    """POST /api/v1/loans/calendar/events/  {title, date, time?, notes?, loan_id?}"""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def post(self, request):
        title = (request.data.get("title") or "").strip()[:200]
        on = parse_date(request.data.get("date") or "")
        if not title or not on:
            return Response({"detail": "Title and date are required."}, status=status.HTTP_400_BAD_REQUEST)
        at = parse_time(request.data.get("time") or "") if request.data.get("time") else None
        tenant_user = request.user.tenant_profile

        loan = None
        loan_id = request.data.get("loan_id")
        if loan_id:
            if not str(loan_id).isdigit():
                return Response({"detail": "Loan not found."}, status=status.HTTP_400_BAD_REQUEST)
            loan = scope_request(LoanApplication.objects.all(), request).filter(pk=loan_id).first()
            if loan is None:
                return Response({"detail": "Loan not found."}, status=status.HTTP_400_BAD_REQUEST)

        event = CalendarEvent.objects.create(
            title=title, date=on, time=at, notes=(request.data.get("notes") or "")[:2000], loan=loan,
            # Branch staff's events belong to their branch; an admin's to the loan's branch (or none).
            branch_id=tenant_user.branch_id if tenant_user.role in BRANCH_SCOPED_ROLES
            else (loan.branch_id if loan else None),
            created_by=tenant_user,
        )
        return Response({"id": event.id}, status=status.HTTP_201_CREATED)


class CalendarEventDetailView(APIView):
    """DELETE /api/v1/loans/calendar/events/<id>/ — creator or business admin."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def delete(self, request, pk):
        tenant_user = request.user.tenant_profile
        event = get_object_or_404(scope_to_branch(CalendarEvent.objects.all(), tenant_user, **EVENT_LOOKUPS), pk=pk)
        if tenant_user.role != "business_admin" and event.created_by_id != tenant_user.id:
            return Response({"detail": "Only the creator or an admin can delete this event."},
                            status=status.HTTP_403_FORBIDDEN)
        event.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
