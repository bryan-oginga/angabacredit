from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.utils.urls import remove_query_param, replace_query_param
from rest_framework.views import APIView

from finance.api.filters import EXPORT_FORMATS, FinancePagination, date_bounds, export_response
from finance.api.mappers.transactions import map_b2c_transaction, map_c2b_transaction
from finance.api.serializers.all_transactions_serlializer import AllTransactionsSerializer
from finance.models.b2c_transactions import MpesaB2CTransaction
from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from lendpoint.common.scoping import scope_request, GL_LOOKUPS, BRANCH_SCOPED_ROLES
from tenant_accounts.permissions.base import can

MANUAL_ORIGINS = ["manual_repayment", "manual", "bulk_import"]
B2C = MpesaB2CTransaction.TransactionStatus

# ?status= is one of the badge values the page shows; each source spells its
# own statuses differently.
STATUS_MAP = {
    "COMPLETED": {"b2c": [B2C.COMPLETED], "c2b": ["completed"], "manual": True},
    "PENDING": {"b2c": [B2C.INITIATED, B2C.PROCESSING], "c2b": ["pending"], "manual": False},
    "FAILED": {"b2c": [B2C.FAILED, B2C.TIMEOUT], "c2b": ["failed", "cancelled"], "manual": False},
}

NAME_FIELDS = ("tenant_user__first_name", "tenant_user__middle_name", "tenant_user__last_name")


def _map_manual_ledger_entry(entry):
    """Map a manual GeneralLedger entry to the unified transaction shape."""
    is_repayment = entry.transaction_type == GeneralLedger.TransactionType.MANUAL_REPAYMENT
    member = entry.member
    loan = entry.loan_application

    return {
        "id": f"manual-{entry.id}",
        "direction": "IN" if is_repayment else "OUT",
        "channel": "MANUAL",
        "flow": "MANUAL",
        "purpose": "REPAYMENT" if is_repayment else "DISBURSEMENT",
        "amount": entry.amount,
        "status": "COMPLETED",
        "member_name": member.full_name if member else None,
        "loan_reference": loan.application_ref if loan else entry.reference,
        "phone_number": member.phone_number if member else "",
        "transaction_ref": entry.payment_reference,
        "completed_at": entry.transaction_date,
        "created_at": entry.created_at,
    }


def _any(prefix, fields, word):
    q = Q()
    for f in fields:
        q |= Q(**{f"{prefix}{f}__icontains": word})
    return q


def _filter_sources(b2c, c2b, manual, params):
    """Apply the page's filters to each source queryset in the database, so
    only matching rows are ever loaded."""
    flow = (params.get("flow") or "").upper()
    if flow == "B2C":
        c2b, manual = c2b.none(), manual.none()
    elif flow == "C2B":
        b2c, manual = b2c.none(), manual.none()
    elif flow == "MANUAL":
        b2c, c2b = b2c.none(), c2b.none()

    purpose = (params.get("purpose") or "").upper()
    if purpose == "REPAYMENT":
        b2c = b2c.none()
        c2b = c2b.filter(is_repayment=True)
        manual = manual.filter(transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT)
    elif purpose == "DISBURSEMENT":
        c2b = c2b.none()
        manual = manual.filter(transaction_type=GeneralLedger.TransactionType.DISBURSEMENT)
    elif purpose == "UNALLOCATED":
        b2c, manual = b2c.none(), manual.none()
        c2b = c2b.filter(is_repayment=False)

    status = STATUS_MAP.get((params.get("status") or "").upper())
    if status:
        b2c = b2c.filter(status__in=status["b2c"])
        c2b = c2b.filter(status__in=status["c2b"])
        if not status["manual"]:
            manual = manual.none()

    start, end = date_bounds(params)
    if start:
        b2c, c2b, manual = (qs.filter(created_at__gte=start) for qs in (b2c, c2b, manual))
    if end:
        b2c, c2b, manual = (qs.filter(created_at__lte=end) for qs in (b2c, c2b, manual))

    # Every word must match one field (name, phone, receipt, loan ref).
    for word in (params.get("search") or "").split():
        b2c = b2c.filter(
            _any("loan_application__applicant__", NAME_FIELDS, word)
            | _any("", ("phone_number", "transaction_receipt", "transaction_id",
                        "loan_application__application_ref"), word)
        )
        # A matched C2B payment's client is the member on its ledger entry.
        c2b = c2b.filter(
            _any("", ("first_name", "last_name", "msisdn", "trans_id", "bill_ref_number"), word)
            | Q(Exists(GeneralLedger.objects.filter(
                _any("member__", NAME_FIELDS, word) | _any("loan_application__", ("application_ref",), word),
                c2b_transaction=OuterRef("pk"),
            )))
        )
        manual = manual.filter(
            _any("member__", NAME_FIELDS + ("tenant_user__phone_number", "membership_number"), word)
            | _any("", ("reference", "loan_application__application_ref", "loan_application__disbursement_reference"), word)
        )
    return b2c, c2b, manual


def _c2b_names(ids):
    """Client name for matched C2B repayments — it lives on the GeneralLedger
    entry's `member` (resolved when the payment was matched), not on M-Pesa's
    payer-profile name fields, which are often blank. One query per page."""
    return {
        row["c2b_transaction_id"]: row["member__tenant_user__first_name"] and (
            f"{row['member__tenant_user__first_name']} {row['member__tenant_user__last_name']}".strip()
        )
        for row in GeneralLedger.objects.filter(
            c2b_transaction_id__in=ids,
            transaction_type=GeneralLedger.TransactionType.REPAYMENT,
        ).values("c2b_transaction_id", "member__tenant_user__first_name", "member__tenant_user__last_name")
    }


def _merged(b2c, c2b, manual, limit=None):
    """The newest `limit` rows across all three sources (all rows when None),
    newest first. Each source is cut to `limit` in SQL before merging, so a
    page never loads more than page × page_size rows per source."""
    cut = (lambda qs: qs.order_by("-created_at")[:limit]) if limit else (lambda qs: qs.order_by("-created_at"))
    c2b_rows = list(cut(c2b))
    names = _c2b_names([tx.id for tx in c2b_rows])
    rows = [map_b2c_transaction(tx) for tx in cut(b2c)]
    rows += [map_c2b_transaction(tx, member_name=names.get(tx.id)) for tx in c2b_rows]
    rows += [_map_manual_ledger_entry(e) for e in cut(manual)]
    rows.sort(key=lambda x: x["created_at"], reverse=True)
    return rows[:limit] if limit else rows


EXPORT_COLUMNS = [
    ("Created", lambda t: t["created_at"]),
    ("Client", lambda t: t["member_name"]),
    ("Phone", lambda t: t["phone_number"]),
    ("Amount", lambda t: t["amount"]),
    ("Receipt Number", lambda t: t["transaction_ref"]),
    ("Reference", lambda t: t["loan_reference"]),
    ("Purpose", lambda t: t["purpose"]),
    ("Flow", lambda t: t["flow"]),
    ("Status", lambda t: t["status"]),
]


class AllTransactionsView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("finance", "view_all")]

    def get(self, request):
        tenant_user = getattr(request.user, "tenant_profile", None)
        member_only = tenant_user is not None and tenant_user.role == "member"
        params = request.query_params

        b2c_qs = MpesaB2CTransaction.objects.select_related(
            "loan_application", "loan_application__applicant", "loan_application__applicant__tenant_user",
        )
        c2b_qs = MpesaC2BTransaction.objects.annotate(
            is_repayment=Exists(
                GeneralLedger.objects.filter(
                    c2b_transaction=OuterRef("pk"),
                    transaction_type=GeneralLedger.TransactionType.REPAYMENT,
                )
            )
        )
        manual_qs = GeneralLedger.objects.filter(
            transaction_type__in=[
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                GeneralLedger.TransactionType.DISBURSEMENT,
            ],
            ledger_origin__in=MANUAL_ORIGINS,
        ).select_related("member", "member__tenant_user", "loan_application")

        if member_only:
            from members.utils.normalize_phone import normalize_phone

            b2c_qs = b2c_qs.filter(loan_application__applicant__tenant_user=tenant_user)
            manual_qs = manual_qs.filter(member__tenant_user=tenant_user)
            # MpesaC2BTransaction has no member FK — it only carries the
            # payer's msisdn — so scope it by normalized phone number instead.
            own_msisdn = normalize_phone(tenant_user.phone_number).lstrip("+")
            c2b_qs = c2b_qs.filter(msisdn__endswith=own_msisdn[-9:]) if len(own_msisdn) >= 9 else c2b_qs.none()

        elif tenant_user is not None and (
            tenant_user.role in BRANCH_SCOPED_ROLES or params.get("branch_id")
        ):
            # Branch/officer scope. C2B rows carry no loan of their own, so they
            # follow the ledger entry that matched them to a loan — unmatched
            # paybill payments can't be attributed to a branch and are left out.
            b2c_qs = scope_request(b2c_qs, request, **GL_LOOKUPS)  # same loan_application__ path
            manual_qs = scope_request(manual_qs, request, **GL_LOOKUPS)
            matched_c2b_ids = scope_request(
                GeneralLedger.objects.filter(c2b_transaction__isnull=False), request, **GL_LOOKUPS,
            ).values("c2b_transaction_id")
            c2b_qs = c2b_qs.filter(id__in=matched_c2b_ids)

        b2c_qs, c2b_qs, manual_qs = _filter_sources(b2c_qs, c2b_qs, manual_qs, params)

        if params.get("export") in EXPORT_FORMATS:
            return export_response(params["export"], "money-in-out", "Money In & Out", EXPORT_COLUMNS,
                                   _merged(b2c_qs, c2b_qs, manual_qs))

        # Callers that still expect the full list (admin app) send no ?page.
        if "page" not in params and "page_size" not in params:
            return Response(AllTransactionsSerializer(_merged(b2c_qs, c2b_qs, manual_qs), many=True).data)

        return self._paged(request, b2c_qs, c2b_qs, manual_qs)

    def _paged(self, request, b2c_qs, c2b_qs, manual_qs):
        """Same response shape as DRF's PageNumberPagination."""
        pager = FinancePagination()
        size = pager.get_page_size(request)
        try:
            page = max(1, int(request.query_params.get("page") or 1))
        except ValueError:
            raise NotFound("Invalid page.")

        count = b2c_qs.count() + c2b_qs.count() + manual_qs.count()
        start = (page - 1) * size
        if page > 1 and start >= count:
            raise NotFound("Invalid page.")

        rows = _merged(b2c_qs, c2b_qs, manual_qs, limit=page * size)[start:]
        url = request.build_absolute_uri()
        nxt = replace_query_param(url, "page", page + 1) if start + size < count else None
        prev = None
        if page > 1:
            prev = remove_query_param(url, "page") if page == 2 else replace_query_param(url, "page", page - 1)
        return Response({
            "count": count, "next": nxt, "previous": prev,
            "results": AllTransactionsSerializer(rows, many=True).data,
        })
