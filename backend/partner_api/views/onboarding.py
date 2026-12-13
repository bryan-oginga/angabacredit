"""
Partner API — files, collateral, guarantors and M-Pesa prompts, so a lender's own
website can run the whole client onboarding: register (members/), upload KYC files
(members/<id>/documents/), apply (loans/), add collateral with its photos and scans
(loans/<id>/collateral/, .../collateral/<cid>/documents/), add guarantors with their
ID (loans/<id>/guarantors/) and pay (loans/<id>/stk-push/).

Files are multipart: POST with a "file" part plus the fields described below.
"""
import json
import logging
import os

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import QueryDict
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from loans.models.loan_application import LoanApplication
from loans.models.loan_gaurantor import LoanGuarantor
from members.models.member import Member
from partner_api.permissions import scope
from partner_api.views.base import PartnerAPIView
from partner_api.views.partner import _performed_by, _strip

logger = logging.getLogger("partner_api")

# Slots on the client record itself — what staff see on the client's KYC tab.
MEMBER_FILE_SLOTS = {
    "id_front": "id_document_front",
    "id_back": "id_document_back",
    "id_document": "identification_document",
    "passport_photo": "tenant_user.profile_picture",   # the photo lives on the login record
    "house_photo": "house_photo",
    "kra_pin": "kra_pin",
    "business_licence": "business_licence",
    "financial_statement": "financial_statement",
    "business_other": "business_other",
}
IMAGE_SLOTS = {"passport_photo", "house_photo"}
FILE_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}
MAX_FILE_BYTES = 10 * 1024 * 1024
API_SOURCE = "API"

# A partner records collateral details; custody, release, valuation updates and sale stay with staff.
COLLATERAL_FIELDS_NOT_ALLOWED = {
    "custody", "custody_since", "released_on", "market_value", "market_value_on", "market_value_source",
}


def _check_upload(upload, allowed):
    if upload is None:
        raise ValidationError({"file": ["Send the file as a multipart 'file' part."]})
    ext = os.path.splitext(upload.name)[1].lower().lstrip(".")
    if ext not in allowed:
        raise ValidationError({"file": [f".{ext} files aren't accepted ({', '.join(sorted(allowed))})."]})
    if upload.size > MAX_FILE_BYTES:
        raise ValidationError({"file": ["Larger than 10 MB."]})


def _doc_rows(queryset):
    from loans.api.views.loan_records import LoanDocumentSerializer
    rows = LoanDocumentSerializer(queryset.select_related("loan", "collateral", "uploaded_by"), many=True).data
    return [{k: v for k, v in row.items() if k != "download_url"} for row in rows]


def _slot(member, field):
    """(object, attribute) a KYC slot is stored on."""
    if field.startswith("tenant_user."):
        return member.tenant_user, field.split(".", 1)[1]
    return member, field


def _member_files(member):
    return {
        "kyc": {slot: bool(getattr(*_slot(member, field))) for slot, field in MEMBER_FILE_SLOTS.items()},
        "documents": _doc_rows(member.documents.all()),
    }


class _MultipartView(PartnerAPIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]


class MemberDocumentsView(_MultipartView):
    """
    GET  — which KYC slots are filled, and the client's other documents.
    POST — {file, kind[, title]}. kind is a KYC slot (id_front, id_back, id_document,
           passport_photo, house_photo, kra_pin, business_licence, financial_statement,
           business_other), which fills or replaces that slot; or a document category
           (id, payslip, statement, photo, other, …), which adds to the client's file.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("members")]

    def get(self, request, pk):
        return Response(_member_files(get_object_or_404(Member.objects.select_related("tenant_user"), pk=pk)))

    def post(self, request, pk):
        from loans.api.views.loan_records import save_document
        from loans.models.loan_document import LoanDocument

        member = get_object_or_404(Member.objects.select_related("tenant_user"), pk=pk)
        upload = request.FILES.get("file")
        kind = (request.data.get("kind") or "").strip()

        if kind in MEMBER_FILE_SLOTS:
            _check_upload(upload, IMAGE_EXTENSIONS if kind in IMAGE_SLOTS else FILE_EXTENSIONS)
            obj, attr = _slot(member, MEMBER_FILE_SLOTS[kind])
            getattr(obj, attr).save(os.path.basename(upload.name), upload, save=False)
            obj.save(update_fields=[attr])
            logger.info("Partner API: %s uploaded for member %s by key %s", kind, member.pk, request.auth.prefix)
            return Response({"kind": kind, **_member_files(member)}, status=status.HTTP_201_CREATED)

        if kind not in LoanDocument.Category.values:
            choices = list(MEMBER_FILE_SLOTS) + list(LoanDocument.Category.values)
            raise ValidationError({"kind": [f"Use one of: {', '.join(choices)}."]})
        _check_upload(upload, FILE_EXTENSIONS)
        try:
            doc = save_document(member=member, upload=upload, title=request.data.get("title", ""),
                                category=kind, imported_from=API_SOURCE)
        except DjangoValidationError as exc:
            raise ValidationError({"file": exc.messages})
        return Response(_doc_rows(LoanDocument.objects.filter(pk=doc.pk))[0], status=status.HTTP_201_CREATED)


class LoanDocumentsView(_MultipartView):
    """
    GET  — the loan's documents.
    POST — {file, category[, title, collateral]}: a logbook or title deed scan, a collateral
           photo, a payslip, a guarantor's ID… collateral is the id of one of this loan's
           collateral items.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        return Response(_doc_rows(loan.documents.all()))

    def post(self, request, pk):
        from loans.api.views.loan_records import save_document
        from loans.models.loan_collateral import LoanCollateral
        from loans.models.loan_document import LoanDocument

        loan = get_object_or_404(LoanApplication.objects.select_related("applicant"), pk=pk)
        category = (request.data.get("category") or "other").strip()
        if category not in LoanDocument.Category.values:
            raise ValidationError({"category": [f"Use one of: {', '.join(LoanDocument.Category.values)}."]})
        collateral = None
        if request.data.get("collateral"):
            collateral = LoanCollateral.objects.filter(pk=request.data["collateral"], loan=loan).first()
            if collateral is None:
                raise ValidationError({"collateral": ["Not one of this loan's collateral items."]})
        upload = request.FILES.get("file")
        _check_upload(upload, FILE_EXTENSIONS)
        doc = save_document(member=loan.applicant, loan=loan, collateral=collateral, upload=upload,
                            title=request.data.get("title", ""), category=category, imported_from=API_SOURCE)
        return Response(_doc_rows(LoanDocument.objects.filter(pk=doc.pk))[0], status=status.HTTP_201_CREATED)


def _form_fields(request):
    """The plain fields of a JSON or multipart body (file parts left out). In a multipart
    body, custom_fields may be sent as a JSON string."""
    data = request.data
    if isinstance(data, QueryDict):
        data = {k: data.get(k) for k in data.keys() if k not in request.FILES}
    else:
        data = dict(data)
    if isinstance(data.get("custom_fields"), str):
        try:
            data["custom_fields"] = json.loads(data["custom_fields"] or "{}")
        except ValueError:
            raise ValidationError({"custom_fields": ["Send a JSON object."]})
    return data


def _category_files(request):
    """[(category, upload)] from file parts named after a document category
    (photo, logbook, title_deed, …); each part may repeat. All checked before anything is saved."""
    from loans.models.loan_document import LoanDocument
    unknown = sorted(set(request.FILES) - set(LoanDocument.Category.values))
    if unknown:
        hint = f"Name file parts after a category: {', '.join(LoanDocument.Category.values)}."
        raise ValidationError({name: [hint] for name in unknown})
    files = [(category, upload) for category in request.FILES for upload in request.FILES.getlist(category)]
    for _, upload in files:
        _check_upload(upload, FILE_EXTENSIONS)
    return files


def _loan_open(loan):
    return loan.loan_status not in (LoanApplication.LoanStatus.CLOSED, LoanApplication.LoanStatus.REJECTED,
                                    LoanApplication.LoanStatus.WRITTEN_OFF)


def _collateral_body(item):
    from loans.api.views.loan_records import LoanCollateralSerializer
    from loans.models.loan_document import LoanDocument
    return {**LoanCollateralSerializer(item).data,
            "documents": _doc_rows(LoanDocument.objects.filter(collateral=item))}


class LoanCollateralView(_MultipartView):
    """
    GET  — the loan's collateral, each item with its photos and scans.
    POST — add an item (the same fields as at application). Send it as JSON, or as multipart
           with the item's files in the same call: file parts named after their category
           (photo, logbook, title_deed, agreement, other…), each may repeat, e.g.
           -F name="Toyota Vitz" -F type=vehicle -F photo=@front.jpg -F photo=@back.jpg -F logbook=@logbook.pdf
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        return Response([_collateral_body(item) for item in loan.collateral.all()])

    def post(self, request, pk):
        from loans.api.views.loan_records import LoanCollateralSerializer, _check_collateral, save_document

        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product", "applicant"), pk=pk)
        if not _loan_open(loan):
            return Response({"detail": "This loan is closed."}, status=status.HTTP_400_BAD_REQUEST)
        data = _strip(_form_fields(request), COLLATERAL_FIELDS_NOT_ALLOWED)
        files = _category_files(request)
        custom, item_type = _check_collateral(data, loan)
        s = LoanCollateralSerializer(data=data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            item = s.save(loan=loan, custom_fields=custom, category=item_type)
            for category, upload in files:
                save_document(member=loan.applicant, loan=loan, collateral=item, upload=upload,
                              category=category, imported_from=API_SOURCE)
        logger.info("Partner API: collateral %s (+%s files) on loan %s by key %s",
                    item.pk, len(files), loan.pk, request.auth.prefix)
        return Response(_collateral_body(item), status=status.HTTP_201_CREATED)


def _collateral_item(pk, cid):
    from loans.models.loan_collateral import LoanCollateral
    return get_object_or_404(LoanCollateral.objects.select_related("loan__loan_product", "loan__applicant"),
                             pk=cid, loan_id=pk)


class LoanCollateralDetailView(PartnerAPIView):
    """
    GET   — one collateral item with its files.
    PATCH — correct its details while the loan is still Pending (after approval it's staff's).
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk, cid):
        return Response(_collateral_body(_collateral_item(pk, cid)))

    def patch(self, request, pk, cid):
        from loans.api.views.loan_records import LoanCollateralSerializer, _check_collateral

        item = _collateral_item(pk, cid)
        if item.loan.loan_status != LoanApplication.LoanStatus.PENDING:
            return Response({"detail": "Collateral can only be changed over the API while the loan is Pending."},
                            status=status.HTTP_400_BAD_REQUEST)
        data = _strip(_form_fields(request), COLLATERAL_FIELDS_NOT_ALLOWED)
        custom, item_type = _check_collateral(data, item.loan, item=item)
        s = LoanCollateralSerializer(item, data=data, partial=True)
        s.is_valid(raise_exception=True)
        s.save(custom_fields=custom, category=item_type)
        return Response(_collateral_body(item))


class CollateralDocumentsView(_MultipartView):
    """
    GET  — the item's photos and scans.
    POST — {file[, category, title]}; category defaults to photo (logbook, title_deed, agreement, other…).
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk, cid):
        from loans.models.loan_document import LoanDocument
        return Response(_doc_rows(LoanDocument.objects.filter(collateral=_collateral_item(pk, cid))))

    def post(self, request, pk, cid):
        from loans.api.views.loan_records import save_document
        from loans.models.loan_document import LoanDocument

        item = _collateral_item(pk, cid)
        if not _loan_open(item.loan):
            return Response({"detail": "This loan is closed."}, status=status.HTTP_400_BAD_REQUEST)
        category = (request.data.get("category") or "photo").strip()
        if category not in LoanDocument.Category.values:
            raise ValidationError({"category": [f"Use one of: {', '.join(LoanDocument.Category.values)}."]})
        upload = request.FILES.get("file")
        _check_upload(upload, FILE_EXTENSIONS)
        doc = save_document(member=item.loan.applicant, loan=item.loan, collateral=item, upload=upload,
                            title=request.data.get("title", ""), category=category, imported_from=API_SOURCE)
        return Response(_doc_rows(LoanDocument.objects.filter(pk=doc.pk))[0], status=status.HTTP_201_CREATED)


# A loan guarantor's details and file slots (LoanGuarantor fields).
GUARANTOR_FIELDS = ("full_name", "phone_number", "email", "national_id", "business_name", "guaranteed_amount")
GUARANTOR_FILE_SLOTS = ("id_document", "secondary_document", "other_document")


class _GuarantorSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanGuarantor
        fields = list(GUARANTOR_FIELDS)


def _guarantor_body(g):
    body = {"id": g.pk, **{f: getattr(g, f) for f in GUARANTOR_FIELDS}}
    if g.guaranteed_amount is not None:
        body["guaranteed_amount"] = str(g.guaranteed_amount)
    body["files"] = {slot: bool(getattr(g, slot)) for slot in GUARANTOR_FILE_SLOTS}
    body["created_at"] = g.created_at
    return body


def _save_guarantor(g, request, data):
    unknown = sorted((set(data) - set(GUARANTOR_FIELDS)) | (set(request.FILES) - set(GUARANTOR_FILE_SLOTS)))
    if unknown:
        raise ValidationError({f: ["Not accepted over the API."] for f in unknown})
    for slot in GUARANTOR_FILE_SLOTS:
        if slot in request.FILES:
            _check_upload(request.FILES[slot], FILE_EXTENSIONS)
    s = _GuarantorSerializer(g, data=data, partial=True)
    s.is_valid(raise_exception=True)
    for field, value in s.validated_data.items():
        setattr(g, field, value)
    for slot in GUARANTOR_FILE_SLOTS:
        if slot in request.FILES:
            upload = request.FILES[slot]
            getattr(g, slot).save(os.path.basename(upload.name), upload, save=False)
    g.save()
    return g


class LoanGuarantorsView(_MultipartView):
    """
    GET  — the loan's guarantors and which of their files are in.
    POST — add one: full_name, phone_number, national_id[, email, business_name, guaranteed_amount],
           as JSON, or multipart with their files: id_document (ID / passport),
           secondary_document (logbook, title deed, business photo…), other_document.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        return Response([_guarantor_body(g) for g in loan.guarantors.filter(is_active=True)])

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        if not _loan_open(loan):
            return Response({"detail": "This loan is closed."}, status=status.HTTP_400_BAD_REQUEST)
        data = _form_fields(request)
        if not any(str(data.get(f) or "").strip() for f in ("full_name", "phone_number", "national_id")):
            raise ValidationError({"full_name": ["Send at least the guarantor's name, phone number or ID number."]})
        g = _save_guarantor(LoanGuarantor(loan_application=loan), request, data)
        logger.info("Partner API: guarantor %s on loan %s by key %s", g.pk, loan.pk, request.auth.prefix)
        return Response(_guarantor_body(g), status=status.HTTP_201_CREATED)


class LoanGuarantorDetailView(_MultipartView):
    """
    GET   — one guarantor.
    PATCH — correct details or add/replace their files (same fields and file parts as POST)
            while the loan is still Pending.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("loans")]

    def _guarantor(self, pk, gid):
        return get_object_or_404(LoanGuarantor.objects.select_related("loan_application"),
                                 pk=gid, loan_application_id=pk, is_active=True)

    def get(self, request, pk, gid):
        return Response(_guarantor_body(self._guarantor(pk, gid)))

    def patch(self, request, pk, gid):
        g = self._guarantor(pk, gid)
        if g.loan_application.loan_status != LoanApplication.LoanStatus.PENDING:
            return Response({"detail": "Guarantors can only be changed over the API while the loan is Pending."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(_guarantor_body(_save_guarantor(g, request, _form_fields(request))))


class LoanStkPushView(PartnerAPIView):
    """
    POST {amount[, phone]} — send an M-Pesa prompt to the client's phone (or another
    number) so they can pay from the website. Returns {id, status, expires_in}. The
    repayment posts itself when M-Pesa confirms, and a repayment.received webhook follows.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("repayments")]

    def post(self, request, pk):
        from integrations.services.stk_status import PROMPT_EXPIRY_SECONDS
        from loans.services.stk_prompt import StkPromptError, phone_hint, send_stk_prompt

        loan = get_object_or_404(LoanApplication.objects.select_related("applicant__tenant_user"), pk=pk)
        try:
            stk_tx = send_stk_prompt(loan, amount=request.data.get("amount"), phone=request.data.get("phone"),
                                     performed_by=_performed_by(request))
        except StkPromptError as exc:
            return Response(exc.payload | {"detail": exc.detail}, status=exc.status_code)
        return Response({"id": str(stk_tx.pk), "status": "processing", "phone_hint": phone_hint(stk_tx._phone),
                         "expires_in": PROMPT_EXPIRY_SECONDS}, status=status.HTTP_202_ACCEPTED)


class StkPushStatusView(PartnerAPIView):
    """GET — where an M-Pesa prompt is (processing, success, failed, cancelled, expired)."""
    permission_classes = PartnerAPIView.permission_classes + [scope("repayments")]

    def get(self, request, stk_id):
        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
        from integrations.services.stk_status import reconcile_pending, status_payload

        stk_tx = MpesaSTKTransaction.objects.filter(pk=stk_id, loan_application__isnull=False).first()
        if stk_tx is None:
            return Response({"detail": "Payment request not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status_payload(reconcile_pending(stk_tx, log_label="PartnerSTKStatus")))
