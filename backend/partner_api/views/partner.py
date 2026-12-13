"""
Endpoints a lender's own system calls with an API key — /api/v1/partner/.

Money only comes *in* through this API (repayments). Approving and
disbursing loans stays with staff in LendPoint, under maker-checker.
"""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from finance.models.general_ledger import GeneralLedger
from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.manual_repayment_service import (
    DuplicateRepayment, RepaymentNotAllowed, record_manual_repayment,
)
from members.api.serializers.add_member_serializer import AddMemberSerializer
from members.models.member import Member
from members.utils.normalize_phone import normalize_phone
from partner_api.permissions import scope
from partner_api.serializers import (
    REPAYMENT_TYPES, PartnerLoanDetailSerializer, PartnerLoanSerializer, PartnerMemberSerializer,
    PartnerMemberUpdateSerializer, PartnerProductSerializer, PartnerRepaymentCreateSerializer,
    PartnerRepaymentSerializer,
)
from partner_api.views.base import PartnerAPIView

logger = logging.getLogger("partner_api")

# Partners send JSON here; files go to members/<id>/documents/ (onboarding.py).
MEMBER_FIELDS_NOT_ALLOWED = {
    "identification_document", "financial_statement", "profile_picture", "business_licence",
    "kra_pin", "business_other", "branch", "id_document_front", "id_document_back", "house_photo",
}
LOAN_FIELDS_NOT_ALLOWED = {
    "affordability_override", "guarantor_id_document", "guarantor_secondary_document",
    "guarantor_other_document", "interest_rate", "processing_fee", "legal_fee_rate",
}


def _performed_by(request):
    key = request.auth
    return f"API key '{key.name}' ({key.prefix})"


def _strip(data, not_allowed):
    rejected = sorted(set(data) & not_allowed)
    if rejected:
        raise ValidationError({field: ["Not accepted over the API."] for field in rejected})
    return data


class PingView(PartnerAPIView):
    """GET — check a key works and see what it may do."""

    def get(self, request):
        key = request.auth
        return Response({
            "ok": True,
            "tenant": request.tenant.schema_name,
            "key": {"name": key.name, "prefix": key.prefix, "scopes": key.scopes},
        })


class MemberListCreateView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("members")]

    def get(self, request):
        qs = Member.objects.select_related("tenant_user").order_by("-id")
        params = request.query_params
        if params.get("phone"):
            phone = normalize_phone(params["phone"])
            qs = qs.filter(tenant_user__phone_number=phone)
        if params.get("id_number"):
            qs = qs.filter(id_number=params["id_number"])
        if params.get("external_ref"):
            qs = qs.filter(external_ref=params["external_ref"])
        return self.paginate(qs, PartnerMemberSerializer)

    def post(self, request):
        data = _strip(dict(request.data), MEMBER_FIELDS_NOT_ALLOWED)
        external_ref = (data.pop("external_ref", "") or "").strip()

        if external_ref and Member.objects.filter(external_ref=external_ref).exists():
            return Response({"external_ref": ["A client with this external_ref already exists."]},
                            status=status.HTTP_409_CONFLICT)

        serializer = AddMemberSerializer(data=data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            member = serializer.save()
            if external_ref:
                member.external_ref = external_ref
                member.save(update_fields=["external_ref"])


        logger.info("Partner API: member %s created by key %s", member.membership_number, request.auth.prefix)
        return Response(PartnerMemberSerializer(member).data, status=status.HTTP_201_CREATED)


class MemberDetailView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("members")]

    def get(self, request, pk):
        member = get_object_or_404(Member.objects.select_related("tenant_user"), pk=pk)
        return Response(PartnerMemberSerializer(member).data)

    def patch(self, request, pk):
        member = get_object_or_404(Member.objects.select_related("tenant_user"), pk=pk)
        serializer = PartnerMemberUpdateSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        unknown = sorted(set(request.data) - set(serializer.fields))
        if unknown:
            return Response({field: ["Can't be changed over the API."] for field in unknown},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(PartnerMemberSerializer(member).data)


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes")


class MemberActivateView(PartnerAPIView):
    """
    POST — activate a client so loans can be created for them. Never sends the client a
    message: the lender's own site owns client communication. A member.activated webhook follows.

    Follows the organisation's settings, so a switched-off check never blocks:
      kyc_verified: true          — records that the lender checked the client's ID. Only needed
                                    when KYC before activation is on and the client isn't verified yet.
      registration_fee_paid: true — records that the client paid the registration fee. Only needed
                                    when a registration fee is switched on and not yet marked paid.
    Refusals carry a `code`: KYC_NOT_VERIFIED, REGISTRATION_FEE_UNPAID, REQUIRED_DETAILS_MISSING,
    DO_NOT_LEND, plus `blockers` listing every reason.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("members")]

    def post(self, request, pk):
        from members.services.member_activation_service import (
            ActivationBlocked, MemberActivationService, activation_blockers, kyc_required, registration_fee_due,
        )

        member = get_object_or_404(Member.objects.select_related("tenant_user__user"), pk=pk)
        if member.is_activated:
            return Response(PartnerMemberSerializer(member).data)
        if member.do_not_lend:
            return Response({"code": "DO_NOT_LEND", "detail": "This client is marked Do not lend."},
                            status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            changed = []
            if kyc_required() and not member.is_kyc_verified and _truthy(request.data.get("kyc_verified", "")):
                member.is_kyc_verified = True
                changed.append("is_kyc_verified")
            if (registration_fee_due() is not None and not member.registration_fee_paid
                    and _truthy(request.data.get("registration_fee_paid", ""))):
                member.registration_fee_paid = True
                changed.append("registration_fee_paid")
            if changed:
                member.save(update_fields=changed)

            blockers = activation_blockers(member)
            if blockers:
                transaction.set_rollback(True)
                return Response(self._refusal(blockers), status=status.HTTP_400_BAD_REQUEST)
            try:
                MemberActivationService.activate(member)
            except ActivationBlocked as exc:
                transaction.set_rollback(True)
                return Response(self._refusal([exc]), status=status.HTTP_400_BAD_REQUEST)
        logger.info("[PartnerAPI] member %s activated by %s (no message sent)", member.pk, _performed_by(request))
        member.refresh_from_db()
        return Response(PartnerMemberSerializer(member).data)

    @staticmethod
    def _refusal(blockers):
        hints = {
            "KYC_NOT_VERIFIED": "Confirm you have checked the client's ID: send kyc_verified: true.",
            "REGISTRATION_FEE_UNPAID": "Once the client has paid the registration fee, send registration_fee_paid: true.",
        }
        first = blockers[0]
        body = {
            "code": first.code,
            "detail": " ".join(hints.get(b.code, str(b)) for b in blockers),
            "blockers": [b.payload() | ({"hint": hints[b.code]} if b.code in hints else {}) for b in blockers],
        }
        if first.code == "KYC_NOT_VERIFIED":      # kept for callers written against the first version
            body["kyc_verified"] = [hints["KYC_NOT_VERIFIED"]]
        return body


class ProductListView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request):
        qs = LoanProduct.objects.filter(is_active=True).order_by("name")
        return Response(PartnerProductSerializer(qs, many=True).data)


class LoanListCreateView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request):
        qs = LoanApplication.objects.select_related("loan_product").order_by("-id")
        params = request.query_params
        if params.get("member_id"):
            qs = qs.filter(applicant_id=params["member_id"])
        if params.get("status"):
            qs = qs.filter(loan_status=params["status"])
        if params.get("external_ref"):
            qs = qs.filter(external_ref=params["external_ref"])
        return self.paginate(qs, PartnerLoanSerializer)

    def post(self, request):
        data = _strip(dict(request.data), LOAN_FIELDS_NOT_ALLOWED)
        external_ref = (data.pop("external_ref", "") or "").strip()
        if "member_id" in data:
            data["applicant"] = data.pop("member_id")
        if "product_id" in data:
            data["loan_product"] = data.pop("product_id")

        if external_ref and LoanApplication.objects.filter(external_ref=external_ref).exists():
            return Response({"external_ref": ["A loan with this external_ref already exists."]},
                            status=status.HTTP_409_CONFLICT)

        serializer = AddLoanApplicationSerializer(data=data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                loan = serializer.save()
                if external_ref:
                    loan.external_ref = external_ref
                    loan.save(update_fields=["external_ref"])
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        logger.info("Partner API: loan %s created by key %s", loan.application_ref, request.auth.prefix)
        loan = LoanApplication.objects.select_related("loan_product").get(pk=loan.pk)
        return Response(PartnerLoanDetailSerializer(loan).data, status=status.HTTP_201_CREATED)


class LoanDetailView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        return Response(PartnerLoanDetailSerializer(loan).data)


class LoanRepaymentsView(PartnerAPIView):
    permission_classes = PartnerAPIView.permission_classes + [scope("repayments")]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        qs = GeneralLedger.objects.filter(loan_application=loan, transaction_type__in=REPAYMENT_TYPES) \
            .order_by("-transaction_date", "-id")
        return self.paginate(qs, PartnerRepaymentSerializer)

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        serializer = PartnerRepaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            loan = record_manual_repayment(
                loan=loan,
                amount=data["amount"],
                payment_date=data["payment_date"],
                payment_method=data["payment_method"],
                reference=data["reference"],
                notes=data.get("notes", ""),
                performed_by=_performed_by(request),
                reject_duplicate_reference=True,
                audit_metadata={"source": "partner_api", "api_key": request.auth.prefix},
            )
        except DuplicateRepayment as exc:
            return Response({"reference": [str(exc)]}, status=status.HTTP_409_CONFLICT)
        except RepaymentNotAllowed as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        logger.info("Partner API: repayment %s on %s by key %s",
                    data["reference"], loan.application_ref, request.auth.prefix)
        return Response(
            {
                "loan_id": loan.id,
                "loan_status": loan.loan_status,
                "outstanding_balance": str(loan.outstanding_balance),
                "is_closed": loan.loan_status == LoanApplication.LoanStatus.CLOSED,
            },
            status=status.HTTP_201_CREATED,
        )


class LoanPayoffView(PartnerAPIView):
    """
    GET ?date=YYYY-MM-DD (default today) — what the client pays to clear the
    loan on that date: {total, principal, interest, fees, penalties, ...}.
    Daily-interest loans (salary advances): interest for the days kept, at
    least the product's minimum; paying this amount closes the loan by itself.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk):
        from datetime import date

        from loans.services import settlement_service
        from settings.utils import tenant_localdate

        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        raw = request.query_params.get("date")
        try:
            on = date.fromisoformat(raw) if raw else tenant_localdate()
        except ValueError:
            raise ValidationError({"date": ["Use YYYY-MM-DD."]})
        try:
            q = settlement_service.quote(loan, on)
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        current = next((l for l in q["lines"] if l["kind"] == "current"), {})
        return Response({
            "loan": loan.pk, "date": q["settle_on"], "total": q["total"], "principal": q["principal"],
            "interest": q["interest"], "fees": q["fees"], "penalties": q["penalties"],
            "interest_days": current.get("interest_days"),
            "outstanding_on_schedule": q["outstanding_now"],
        })
