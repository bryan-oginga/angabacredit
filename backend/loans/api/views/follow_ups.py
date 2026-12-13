# loans/api/views/follow_ups.py
"""
GET /api/v1/loans/follow-ups/?filter=all|promises_today|broken|no_contact

The overdue follow-up list for a loan officer (staff app and web): every
running loan the staffer can see with an unpaid instalment past its due date,
with the client's phone numbers, how late and how much, and the last contact
note (promise to pay included). Promises due today come first, then the
longest overdue. Calls and notes go through the existing
loan-applications/<id>/notes/ endpoint.
"""
from django.db.models import DecimalField, Min, OuterRef, Subquery, Sum
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from lendpoint.common.scoping import scope_request
from loans.models import LoanApplication, LoanNote, LoanRepaymentSchedule
from settings.utils import tenant_localdate
from tenant_accounts.permissions.base import can

RUNNING = [LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED]


def _overdue_rows(today):
    return LoanRepaymentSchedule.objects.filter(loan=OuterRef("pk"), is_paid=False, due_date__lt=today)


class FollowUpListView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request):
        today = tenant_localdate()
        overdue = _overdue_rows(today)
        qs = (
            LoanApplication.objects
            .filter(loan_status__in=RUNNING)
            .annotate(
                oldest_due=Subquery(overdue.values("loan").annotate(d=Min("due_date")).values("d")[:1]),
                amount_overdue=Subquery(
                    overdue.values("loan")
                    .annotate(s=Sum("amount_due") + Sum("penalty_amount") - Sum("amount_paid"))
                    .values("s")[:1],
                    output_field=DecimalField(max_digits=14, decimal_places=2),
                ),
            )
            .filter(oldest_due__isnull=False)
            .select_related("applicant__tenant_user", "loan_product", "assigned_officer")
        )
        qs = scope_request(qs, request)
        loans = list(qs)

        last_notes = {}
        for note in (LoanNote.objects.filter(loan__in=[l.pk for l in loans]).select_related("author")
                     .order_by("loan_id", "-contacted_on", "-created_at")):
            last_notes.setdefault(note.loan_id, note)

        rows = []
        for loan in loans:
            member = loan.applicant
            note = last_notes.get(loan.pk)
            promise = note.promise_date if note else None
            if promise == today:
                promise_state = "due_today"
            elif promise and promise < today:
                promise_state = "broken"
            elif promise:
                promise_state = "upcoming"
            else:
                promise_state = ""
            officer = loan.assigned_officer
            rows.append({
                "loan_id": loan.pk,
                "application_ref": loan.application_ref,
                "product": loan.loan_product.name if loan.loan_product else "",
                "member_id": member.pk,
                "client_name": member.full_name,
                "phone": member.phone_number,
                "alt_phone": getattr(member, "alt_phone", "") or "",
                "days_overdue": (today - loan.oldest_due).days,
                "amount_overdue": str(loan.amount_overdue or 0),
                "outstanding_balance": str(loan.outstanding_balance or 0),
                "officer": f"{officer.first_name} {officer.last_name}".strip() if officer else "",
                "last_contact": None if note is None else {
                    "text": note.text,
                    "contact_method": note.contact_method,
                    "contacted_on": note.contacted_on.isoformat() if note.contacted_on else None,
                    "responded": note.responded,
                    "promise_date": promise.isoformat() if promise else None,
                    "promise_amount": str(note.promise_amount) if note.promise_amount is not None else None,
                    "by": (f"{note.author.first_name} {note.author.last_name}".strip()
                           if note.author_id else note.author_name or ""),
                },
                "promise_state": promise_state,
                "contacted_today": bool(note and note.contacted_on == today),
            })

        wanted = request.query_params.get("filter", "all")
        if wanted == "promises_today":
            rows = [r for r in rows if r["promise_state"] == "due_today"]
        elif wanted == "broken":
            rows = [r for r in rows if r["promise_state"] == "broken"]
        elif wanted == "no_contact":
            rows = [r for r in rows if r["last_contact"] is None]

        order = {"due_today": 0, "broken": 1}
        rows.sort(key=lambda r: (order.get(r["promise_state"], 2), r["contacted_today"], -r["days_overdue"]))
        return Response({
            "as_of": today.isoformat(),
            "count": len(rows),
            "total_overdue": str(sum((float(r["amount_overdue"]) for r in rows), 0.0)),
            "results": rows,
        })
