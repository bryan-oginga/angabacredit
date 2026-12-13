"""
/api/v1/commissions/ — staff side of commissions.

    GET  overview/?earner_type=client|staff&period=YYYY-MM   per-earner totals (commissions.view)
    GET  ?earner_type=&earner_id=&status=&period=&kind=     the commissions   (commissions.view)
    POST <id>/cancel/                                        cancel an unpaid one (commissions.pay)
    GET  payouts/?earner_type=&earner_id=                    payment history   (commissions.view)
    POST payouts/                                            record a payment  (commissions.pay)
    POST payouts/<id>/void/                                  undo a payment    (commissions.pay)
    GET  mine/                                               the signed-in staff member's own

The client's own view is /api/v1/portal/commissions/ (portal_views.py).
"""
from datetime import date

from django.db.models import Count, Q, Sum
from rest_framework import generics, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commissions.api.serializers import (
    CommissionSerializer, OwnCommissionSerializer, PayoutCreateSerializer, PayoutSerializer,
    member_brief, staff_brief,
)
from commissions.models import Commission, CommissionPayout, EarnerType
from commissions.services.commission_service import (
    ZERO, CommissionService, current_period, earner_filter, settings_summary,
)
from commissions.services.referrals import registration_url
from tenant_accounts.permissions.base import can
from settings.utils import tenant_currency_symbol as _sym

S = Commission.Status


def _parse_period(value):
    """'YYYY-MM' → date(YYYY, MM, 1), or None."""
    try:
        y, m = (value or "").split("-")
        return date(int(y), int(m), 1)
    except (ValueError, TypeError):
        return None


def _filtered(qs, params):
    if params.get("earner_type") in (EarnerType.CLIENT, EarnerType.STAFF):
        qs = qs.filter(earner_type=params["earner_type"])
        if params.get("earner_id", "").isdigit():
            qs = qs.filter(earner_filter(params["earner_type"], int(params["earner_id"])))
    if params.get("status") in S.values:
        qs = qs.filter(status=params["status"])
    elif params.get("status") == "unpaid":
        qs = qs.filter(status__in=[S.PENDING, S.PARTIAL])
    if params.get("kind") in Commission.Kind.values:
        qs = qs.filter(kind=params["kind"])
    period = _parse_period(params.get("period"))
    if period:
        qs = qs.filter(period=period)
    return qs


class CommissionOverviewView(APIView):
    """One row per earner of the given type: this month's earnings and all-time earned / paid / owed."""

    permission_classes = [IsAuthenticated, can("commissions", "view")]

    def get(self, request):
        earner_type = request.query_params.get("earner_type") or EarnerType.STAFF
        if earner_type not in (EarnerType.CLIENT, EarnerType.STAFF):
            return Response({"detail": "earner_type must be client or staff."}, status=400)
        period = _parse_period(request.query_params.get("period")) or current_period()
        key = "member_id" if earner_type == EarnerType.CLIENT else "staff_id"

        live = Commission.objects.filter(earner_type=earner_type).exclude(status=S.REVERSED)
        all_time = {
            r[key]: r for r in live.values(key).annotate(
                earned=Sum("amount"), paid=Sum("paid_amount"),
                clients=Count("id", filter=Q(kind=Commission.Kind.REFERRAL)),
                loans_cleared=Count("id", filter=Q(kind=Commission.Kind.LOAN_CLEARED)),
            ).order_by()
        }
        this_month = {
            r[key]: r for r in live.filter(period=period).values(key).annotate(
                earned=Sum("amount"),
                clients=Count("id", filter=Q(kind=Commission.Kind.REFERRAL)),
                loans_cleared=Count("id", filter=Q(kind=Commission.Kind.LOAN_CLEARED)),
                bonus=Sum("amount", filter=Q(kind=Commission.Kind.TARGET_BONUS)),
            ).order_by()
        }

        if earner_type == EarnerType.CLIENT:
            from members.models import Member
            people = {m.pk: member_brief(m) for m in Member.objects.filter(pk__in=all_time).select_related("tenant_user")}
        else:
            from tenant_accounts.models import TenantUser
            people = {t.pk: staff_brief(t) for t in TenantUser.objects.filter(pk__in=all_time)}

        rows = []
        for pk, a in all_time.items():
            m = this_month.get(pk) or {}
            rows.append({
                "earner": people.get(pk),
                "month": {
                    "clients": m.get("clients") or 0,
                    "loans_cleared": m.get("loans_cleared") or 0,
                    "earned": m.get("earned") or ZERO,
                    "bonus": m.get("bonus") or ZERO,
                },
                "all_time": {
                    "clients": a["clients"] or 0,
                    "loans_cleared": a["loans_cleared"] or 0,
                    "earned": a["earned"] or ZERO,
                    "paid": a["paid"] or ZERO,
                    "pending": (a["earned"] or ZERO) - (a["paid"] or ZERO),
                },
            })
        rows.sort(key=lambda r: (r["month"]["earned"], r["all_time"]["pending"]), reverse=True)

        return Response({
            "settings": settings_summary(),
            "earner_type": earner_type,
            "period": period.strftime("%Y-%m"),
            "month_totals": CommissionService.totals(live.filter(period=period)),
            "all_time_totals": CommissionService.totals(live),
            "earners": rows,
        })


class _Pagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 500


class CommissionListView(generics.ListAPIView):
    serializer_class = CommissionSerializer
    pagination_class = _Pagination
    permission_classes = [IsAuthenticated, can("commissions", "view")]

    def get_queryset(self):
        qs = Commission.objects.select_related(
            "member__tenant_user", "staff", "referred_member__tenant_user", "loan", "payout",
        )
        return _filtered(qs, self.request.query_params)


class CommissionCancelView(APIView):
    permission_classes = [IsAuthenticated, can("commissions", "pay")]

    def post(self, request, pk):
        try:
            c = CommissionService.cancel(commission_id=pk, user=request.user)
        except Commission.DoesNotExist:
            return Response({"detail": "Commission not found."}, status=404)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        from tenantaudit.activity import log_event
        who = c.earner.full_name if c.earner_type == EarnerType.CLIENT else f"{c.staff.first_name} {c.staff.last_name}"
        log_event(
            "client" if c.earner_type == EarnerType.CLIENT else "staff", "commission_cancel",
            f"Cancelled a {_sym()} {c.amount:,.2f} commission for {who}",
            object_type="Commission", object_id=c.pk, member_id=c.member_id,
        )
        return Response(CommissionSerializer(c).data)


class PayoutListCreateView(APIView):

    def get_permissions(self):
        action = "pay" if self.request.method == "POST" else "view"
        return [IsAuthenticated(), can("commissions", action)()]

    def get(self, request):
        qs = CommissionPayout.objects.select_related("member__tenant_user", "staff", "paid_by")
        p = request.query_params
        if p.get("earner_type") in (EarnerType.CLIENT, EarnerType.STAFF):
            qs = qs.filter(earner_type=p["earner_type"])
            if p.get("earner_id", "").isdigit():
                qs = qs.filter(earner_filter(p["earner_type"], int(p["earner_id"])))
        return Response(PayoutSerializer(qs[:200], many=True).data)

    def post(self, request):
        ser = PayoutCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        # A month-end pay run: only what was earned in that month or before.
        period_to = _parse_period(d.get("period_to"))
        try:
            payout = CommissionService.pay_out(
                earner_type=d["earner_type"], earner_id=d["earner_id"], paid_by=request.user,
                method=d["method"], reference=d.get("reference", ""), note=d.get("note", ""),
                amount=d.get("amount"), period_to=period_to,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        from tenantaudit.activity import log_event
        is_client = payout.earner_type == EarnerType.CLIENT
        who = payout.member.full_name if is_client else f"{payout.staff.first_name} {payout.staff.last_name}"
        log_event(
            "client" if is_client else "staff", "commission_paid",
            f"Recorded a {_sym()} {payout.amount:,.2f} commission payment to {who} ({payout.get_method_display()}"
            + (f", {payout.reference}" if payout.reference else "") + ")",
            object_type="CommissionPayout", object_id=payout.pk, member_id=payout.member_id,
        )
        return Response(PayoutSerializer(payout).data, status=status.HTTP_201_CREATED)


class PayoutVoidView(APIView):
    permission_classes = [IsAuthenticated, can("commissions", "pay")]

    def post(self, request, pk):
        try:
            snap = CommissionService.void_payout(payout_id=pk)
        except CommissionPayout.DoesNotExist:
            return Response({"detail": "Payment not found."}, status=404)
        from tenantaudit.activity import log_event
        log_event(
            "client" if snap.earner_type == EarnerType.CLIENT else "staff", "commission_void",
            f"Voided a {_sym()} {snap.amount:,.2f} commission payment"
            + (f" ({snap.reference})" if snap.reference else "") + ". What it covered is owed again.",
            object_type="CommissionPayout", object_id=snap.pk, member_id=snap.member_id,
        )
        return Response({"detail": "Payment voided."})


def own_summary(qs, payouts, *, link, code, earner_type):
    """Shared shape for a staff member's or client's own commissions."""
    from commissions.services.commission_service import _governance, counted_toward_target, referral_target
    period = current_period()
    target = referral_target(_governance(), earner_type)
    months = [
        {"period": r["period"].strftime("%Y-%m"), "clients": r["clients"],
         "loans_cleared": r["loans_cleared"], "earned": r["earned"] or ZERO, "paid": r["paid"] or ZERO}
        for r in qs.exclude(status=S.REVERSED).values("period").annotate(
            clients=Count("id", filter=Q(kind=Commission.Kind.REFERRAL)),
            loans_cleared=Count("id", filter=Q(kind=Commission.Kind.LOAN_CLEARED)),
            earned=Sum("amount"), paid=Sum("paid_amount"),
        ).order_by("-period")[:12]
    ]
    return {
        "settings": settings_summary(),
        # Referral target: new clients counted toward the next payout (0 when there's no target).
        "target_progress": counted_toward_target(qs) % target if target else 0,
        "code": code,
        "registration_link": link,
        "totals": CommissionService.totals(qs),
        "this_month": CommissionService.totals(qs.filter(period=period)),
        "period": period.strftime("%Y-%m"),
        "months": months,
        "commissions": OwnCommissionSerializer(
            qs.select_related("referred_member__tenant_user", "payout")[:100], many=True,
        ).data,
        "payouts": [
            {"id": p.pk, "amount": p.amount, "method": p.get_method_display(),
             "reference": p.reference, "paid_at": p.paid_at}
            for p in payouts[:50]
        ],
    }


def _signup_link(code):
    from members.services.member_approval import self_registration_enabled
    return registration_url(code) if code and self_registration_enabled() else None


class StaffOptionsView(APIView):
    """GET /commissions/staff-options/ — active staff for the client form's "Brought in by" picker."""

    permission_classes = [IsAuthenticated, can("members", ("add", "change"))]

    def get(self, request):
        from tenant_accounts.models import TenantUser
        staff = (
            TenantUser.objects.filter(is_active=True).exclude(role__in=("member", "investor"))
            .order_by("first_name", "last_name")
        )
        return Response([staff_brief(t) for t in staff])


class MyCommissionsView(APIView):
    """GET /commissions/mine/ — the signed-in staff member's own commissions and target progress."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tu = getattr(request.user, "tenant_profile", None)
        if tu is None or tu.role in ("member", "investor"):
            return Response({"detail": "Staff only."}, status=403)
        qs = Commission.objects.filter(earner_type=EarnerType.STAFF, staff=tu)
        payouts = CommissionPayout.objects.filter(earner_type=EarnerType.STAFF, staff=tu)
        return Response(own_summary(qs, payouts, link=_signup_link(tu.staff_id), code=tu.staff_id,
                                    earner_type=EarnerType.STAFF))
