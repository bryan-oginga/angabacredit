from datetime import timedelta

from django.utils.dateparse import parse_datetime
from django.utils.timezone import now as timezone_now
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from finance.models.general_ledger import GeneralLedger
from portal.api.views.mixins import MemberResolveMixin
from portal.api.serializers.statement_serializer import StatementLineSerializer

import logging
logger = logging.getLogger("portal.statements")


class StatementPagination(PageNumberPagination):
    page_size             = 20
    page_size_query_param = "limit"
    max_page_size         = 200


class MemberStatementView(MemberResolveMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        member, err = self.resolve_member(request)
        if err:
            return err

        qs           = GeneralLedger.objects.filter(member=member).order_by("-transaction_date")
        range_param  = request.query_params.get("range")
        date_from    = request.query_params.get("from")
        date_to      = request.query_params.get("to")
        category     = request.query_params.get("category")
        today        = timezone_now().date()

        if range_param == "30d":
            qs = qs.filter(transaction_date__date__gte=today - timedelta(days=30))
        elif range_param == "3m":
            qs = qs.filter(transaction_date__date__gte=today - timedelta(days=90))
        elif range_param == "6m":
            qs = qs.filter(transaction_date__date__gte=today - timedelta(days=180))
        elif range_param == "year":
            qs = qs.filter(transaction_date__year=today.year)
        elif range_param == "custom":
            if date_from:
                qs = qs.filter(transaction_date__date__gte=date_from)
            if date_to:
                qs = qs.filter(transaction_date__date__lte=date_to)

        CATEGORY_MAP = {
            "loan":     [GeneralLedger.TransactionType.REPAYMENT,  GeneralLedger.TransactionType.DISBURSEMENT, GeneralLedger.TransactionType.FEE],
        }
        if category and category in CATEGORY_MAP:
            qs = qs.filter(transaction_type__in=CATEGORY_MAP[category])

        paginator  = StatementPagination()

        # ?include_events=1 (mobile app): also list loan events that move no
        # money through the ledger — a rollover, a late-payment penalty, an
        # early-repayment discount — so the client's Activity is complete.
        # The web portal doesn't pass it and keeps the plain ledger.
        if request.query_params.get("include_events") == "1":
            from portal.labels import client_event_lines
            events = client_event_lines(member, range_param, date_from, date_to, today)
            lines = sorted(
                list(StatementLineSerializer(qs, many=True).data) + events,
                # Real datetimes, not strings: ledger and event timestamps can
                # carry different UTC offsets.
                key=lambda line: parse_datetime(str(line["date"])) or timezone_now(),
                reverse=True,
            )
            page = paginator.paginate_queryset(lines, request)
            return paginator.get_paginated_response(page)

        page       = paginator.paginate_queryset(qs, request)
        serializer = StatementLineSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)