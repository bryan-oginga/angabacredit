from django.db.models import Min, Q
import json
import logging

import cloudinary.exceptions
from lendpoint.common.scoping import branch_q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.generics import ListCreateAPIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend

from loans.models.loan_application import LoanApplication
from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.api.serializers.loan_list_serializer import LoanApplicationsListSerializer
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from tenant_accounts.permissions.base import can

logger = logging.getLogger(__name__)

# Fields that arrive as JSON strings when the request is multipart/form-data
JSON_FIELDS = ["guarantor", "custom_fields", "collateral", "extra_fees", "payee"]

# Cloudinary rejection messages → user-friendly text
CLOUDINARY_ERRORS = {
    "password-protected": "One of the uploaded files is password-protected. Please remove the password and try again.",
    "invalid image":       "One of the uploaded files is not a valid image.",
    "file too large":      "One of the uploaded files exceeds the maximum allowed size.",
    "format":              "One of the uploaded files has an unsupported format.",
}


class AddLoanApplicationCreateView(ListCreateAPIView):
    queryset          = LoanApplication.objects.all().order_by('-id')
    serializer_class  = AddLoanApplicationSerializer
    permission_classes = [IsAuthenticated, can("loans", GET="view", POST="add")]

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "staff_form": True}

    def create(self, request, *args, **kwargs):
        logger.info("=" * 60)
        logger.info("📋 LOAN APPLICATION REQUEST")
        logger.info(f"User:         {request.user.email}")
        logger.info(f"Content-Type: {request.content_type}")
        logger.info("=" * 60)

        # ── Normalise data ─────────────────────────────────────────────────────
        # When files are attached the frontend sends multipart/form-data.
        # Nested objects (guarantor) arrive as JSON strings and must be parsed
        # before the serializer sees them.

        is_multipart = request.content_type and "multipart" in request.content_type

        if is_multipart:
            data = {}

            # Scalar fields
            for key in request.data:
                if key in JSON_FIELDS:
                    continue
                values = request.data.getlist(key)
                data[key] = values[0] if len(values) == 1 else values

            # Parse JSON string fields
            for field in JSON_FIELDS:
                raw = request.data.get(field)
                if raw is None:
                    continue
                if isinstance(raw, str):
                    try:
                        data[field] = json.loads(raw)
                    except (json.JSONDecodeError, TypeError):
                        return Response(
                            {
                                "success":  False,
                                "errors":   {field: [f"Invalid format — could not parse '{field}'."]},
                                "readable": f"Invalid data in '{field}'. Please try again.",
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                else:
                    data[field] = raw

            # File uploads — guarantor documents
            for key in request.FILES:
                data[key] = request.FILES[key]

        else:
            # Plain JSON body — use as-is
            data = request.data

        logger.info(f"Parsed data keys: {list(data.keys())}")

        # ── Validate ───────────────────────────────────────────────────────────
        serializer = self.get_serializer(data=data)

        if not serializer.is_valid():
            logger.error(f"❌ Loan application validation failed: {serializer.errors}")
            return Response(
                {
                    "success":  False,
                    "message":  "Please fix the errors below.",
                    "errors":   serializer.errors,
                    "readable": _flatten_errors(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Save ───────────────────────────────────────────────────────────────
        try:
            loan = serializer.save()
            logger.info(f"✅ Loan application created: {loan.application_ref}")
            return Response(
                {
                    "success": True,
                    "message": "Loan application submitted successfully.",
                    "data":    {"application_ref": loan.application_ref, "id": loan.id,
                                # In the order sent, so the form can attach each item's photos.
                                "collateral_ids": list(loan.collateral.order_by("id").values_list("id", flat=True))},
                },
                status=status.HTTP_201_CREATED,
            )

        except cloudinary.exceptions.BadRequest as exc:
            msg = str(exc).lower()
            logger.warning(f"⚠️ Cloudinary rejected file: {exc}")
            friendly = next(
                (v for k, v in CLOUDINARY_ERRORS.items() if k in msg),
                f"File upload failed: {exc}",
            )
            return Response(
                {"success": False, "message": friendly, "readable": friendly},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except DjangoValidationError as exc:
            if hasattr(exc, 'message_dict'):
                readable    = _flatten_errors(exc.message_dict)
                non_field   = exc.message_dict.get('__all__', [])
                if non_field:
                    readable = non_field[0]
            else:
                messages = exc.messages if hasattr(exc, 'messages') else [str(exc)]
                readable = messages[0] if messages else str(exc)

            logger.warning(f"⚠️ Loan application blocked by validation: {readable}")
            return Response(
                {"success": False, "message": readable, "readable": readable},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except DRFValidationError as exc:
            # Rules the model checks on save: loan limit, one loan at a time…
            errors = exc.detail if isinstance(exc.detail, dict) else {"__all__": exc.detail}
            readable = _flatten_errors(errors)
            logger.warning(f"⚠️ Loan application refused on save: {readable}")
            return Response(
                {"success": False, "message": readable, "readable": readable, "errors": errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception as exc:
            from lendpoint.common.api_errors import server_error
            return Response(
                server_error(exc, "creating a loan application"),
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class LoanApplicationsListView(BranchScopedQuerysetMixin, ListCreateAPIView):
    lookup_field       = 'id'
    serializer_class   = LoanApplicationsListSerializer
    permission_classes = [IsAuthenticated, can("loans", GET="view", POST="add")]
    filter_backends    = [DjangoFilterBackend]
    filterset_fields   = ['applicant', 'loan_status']
    # The Loan Applications list page fetches this endpoint once and does its
    # own client-side search/status-filter/pagination over the full result
    # set (same reasoning as BranchListCreateView). With the default
    # PageNumberPagination (PAGE_SIZE=20) this silently truncated every
    # tenant/branch to its 20 most recent loans — anything older was
    # invisible on the list page even though it still existed and was
    # reachable by direct ID or by an `applicant=`/`loan_status=` filtered
    # request (which happened to fit within the first page).
    pagination_class  = None

    def get_queryset(self):
        qs = (LoanApplication.objects.all().order_by('-id')
              .select_related('sub_status', 'applicant__tenant_user', 'applicant__account_manager',
                              'loan_product', 'branch')
              .prefetch_related('collateral')
              # display_status reads this instead of a query per loan.
              .annotate(oldest_unpaid_due=Min('repayment_schedule__due_date',
                                              filter=Q(repayment_schedule__is_paid=False))))
        qs = self.scope_to_branch(qs)

        # Admin/manager convenience filter — e.g. the branch switcher in the
        # nav. Distinct from scope_to_branch: that restricts a branch_manager/
        # loan_officer to their own branch; this narrows further for anyone,
        # on request, and is a no-op if it doesn't match their own scope.
        branch_id = self.request.query_params.get('branch_id')
        if branch_id:
            qs = qs.filter(branch_q("branch_id", branch_id)) if str(branch_id).isdigit() else qs

        # ?sub_status=<id> | none — the lender's own sub-statuses (loans.LoanSubStatus).
        from loans.services.sub_status import filter_loans
        qs = filter_loans(qs, self.request.query_params.get('sub_status'))

        # ?account_manager=<staff id> | none — the client's account manager.
        manager = self.request.query_params.get('account_manager')
        if manager == "none":
            qs = qs.filter(applicant__account_manager__isnull=True)
        elif manager and str(manager).isdigit():
            qs = qs.filter(applicant__account_manager_id=int(manager))

        return qs

    def list(self, request, *args, **kwargs):
        # Principal / interest outstanding per loan, from one schedule query for the whole list.
        from loans.services.outstanding_split import outstanding_split
        qs = self.filter_queryset(self.get_queryset())
        # ?card=<key> — the loans behind a dashboard card.
        from analytics.services.dashboard_cards import CARDS, card_loans
        card = request.query_params.get('card')
        if card in CARDS:
            qs, self._card_amounts = card_loans(card, qs, request)
        loans = list(qs)
        self._outstanding_split = outstanding_split(loans)
        return Response(self.get_serializer(loans, many=True).data)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        split = getattr(self, "_outstanding_split", None)
        if split is not None:
            context["outstanding_split"] = split
        context["card_amounts"] = getattr(self, "_card_amounts", None)
        return context


# ── Helpers ────────────────────────────────────────────────────────────────────

def _flatten_errors(errors, prefix=""):
    messages = []
    for field, error in errors.items():
        if field == '__all__':
            for item in (error if isinstance(error, list) else [error]):
                messages.append(str(item))
            continue
        label      = field.replace("_", " ").capitalize()
        full_label = f"{prefix}{label}" if prefix else label
        if isinstance(error, dict):
            if error:
                messages.append(_flatten_errors(error, prefix=f"{full_label} - "))
        elif isinstance(error, list):
            for i, item in enumerate(error):
                if isinstance(item, dict):
                    if item:
                        messages.append(_flatten_errors(item, prefix=f"{full_label} #{i+1} - "))
                elif item:
                    messages.append(f"{full_label}: {item}")
        elif error:
            messages.append(f"{full_label}: {error}")
    return " | ".join(messages)

class LoanApplicationsExportView(LoanApplicationsListView):
    """
    POST /api/v1/loans/loan-applications/export/
        {"type": "xlsx" | "pdf", "ids": [loan ids filtered on screen] | omitted for all, "filters": "Status: Active …"}

    The list page filters and searches in the browser, so it sends the ids it
    shows; they're still limited to the loans this user may see (branch scoping).
    """
    permission_classes = [IsAuthenticated, can("loans", "view")]
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        from lendpoint.common.table_export import currency_symbol, file_response
        from loans.services.export import build_pdf, build_xlsx

        qs = self.get_queryset().select_related(
            "applicant__tenant_user", "loan_product", "branch", "assigned_officer")
        ids = request.data.get("ids")
        if isinstance(ids, list):
            qs = qs.filter(id__in=[i for i in ids if str(i).isdigit()])
        note = str(request.data.get("filters") or "")[:200]

        fmt = "pdf" if request.data.get("type") == "pdf" else "xlsx"
        content = (build_pdf(qs, currency_symbol(), filters_note=note) if fmt == "pdf"
                   else build_xlsx(qs, currency_symbol()))
        try:
            from tenantaudit.activity import log_event
            log_event("loan", "export", f"Exported {qs.count()} loan applications ({fmt})")
        except Exception:
            pass
        return file_response(content, fmt, "loan-applications")
