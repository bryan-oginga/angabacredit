"""
Notes and collateral on a loan.

  GET/POST          /api/v1/loans/loan-applications/<pk>/notes/
  GET/POST          /api/v1/loans/loan-applications/<pk>/collateral/
  PATCH/DELETE      /api/v1/loans/loan-applications/<pk>/collateral/<cid>/
  GET/POST          /api/v1/members/<member_id>/notes/      (all of a client's notes)
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models import LoanApplication, LoanCollateral, LoanDocument, LoanNote
from tenant_accounts.permissions.base import can


class LoanNoteSerializer(serializers.ModelSerializer):
    loan_ref = serializers.CharField(source="loan.application_ref", read_only=True, default=None)
    author   = serializers.SerializerMethodField()

    class Meta:
        model = LoanNote
        fields = ["id", "loan", "loan_ref", "text", "author", "contact_method", "contacted_on", "responded",
                  "promise_date", "promise_amount", "imported_from", "created_at"]
        read_only_fields = ["id", "loan", "loan_ref", "author", "imported_from", "created_at"]

    def get_author(self, obj):
        if obj.author_id:
            return f"{obj.author.first_name} {obj.author.last_name}".strip()
        return obj.author_name


from loans.services.collateral_values import CollateralFiguresMixin


class LoanCollateralSerializer(CollateralFiguresMixin, serializers.ModelSerializer):
    class Meta:
        model = LoanCollateral
        fields = ["id", "type", "type_label", "category", "category_name", "name", "description", "condition", "value_new", "valuation",
                  "forced_sale_value", "valuation_date", "custody",
                  "custody_since", "released_on", "registration_number", "logbook_number", "chassis_number",
                  "serial_number", "make_model", "model_number", "colour", "year_of_manufacture", "mileage",
                  "engine_number", "location", "latitude", "longitude", "insurance_expiry", "tracker_expiry", "custom_fields",
                  "market_value", "market_value_on", "market_value_source", "sale_below_market_reason",
                  "sold_on", "sale_price", "sale_costs", "buyer_name", "buyer_phone", "sale_reference",
                  "sale_applied", "sale_surplus", "sale_shortfall_written_off", "buybacks",
                  "imported_from", "created_at", "updated_at", "figures"]
        # category is set by the views, checked against the loan's product (_check_collateral).
        read_only_fields = ["id", "category", "imported_from", "created_at", "updated_at", "sold_on", "sale_price", "sale_costs",
                            "buyer_name", "buyer_phone", "sale_reference", "sale_applied", "sale_surplus",
                            "sale_shortfall_written_off", "sale_below_market_reason"]

    buybacks = serializers.SerializerMethodField()
    figures = serializers.SerializerMethodField()
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)

    def validate_type(self, value):
        from loans.models import CollateralType
        unchanged = self.instance is not None and self.instance.type == value
        if not unchanged and not CollateralType.valid_key(value):
            raise serializers.ValidationError("Unknown collateral type.")
        return value

    def get_buybacks(self, obj):
        return [{
            "id": b.id, "status": b.status, "status_display": b.get_status_display(), "quoted_on": b.quoted_on,
            "balance": str(b.balance), "waiver_amount": str(b.waiver_amount), "amount_to_pay": str(b.amount_to_pay),
            "reason": b.reason, "requested_by": b.requested_by, "decided_by": b.decided_by,
            "decision_note": b.decision_note, "created_at": b.created_at,
        } for b in obj.buybacks.all()]

    def validate_custody(self, value):
        # Sold goes through Record sale (loans.services.collateral_sale), which posts the proceeds.
        current = self.instance.custody if self.instance else None
        if value == LoanCollateral.Custody.SOLD and current != LoanCollateral.Custody.SOLD:
            raise serializers.ValidationError("Use Record sale to mark an item sold.")
        if current == LoanCollateral.Custody.SOLD and value != current:
            raise serializers.ValidationError("A sold item can't be changed back.")
        return value

    def validate(self, attrs):
        from lendpoint.common.geo import valid
        if "latitude" in attrs or "longitude" in attrs:
            lat, lng = attrs.get("latitude"), attrs.get("longitude")
            if (lat is None) != (lng is None):
                raise serializers.ValidationError({"latitude": "Set both latitude and longitude, or clear both."})
            if lat is not None and not valid(lat, lng):
                raise serializers.ValidationError({"latitude": "That isn't a valid map location."})
        return attrs


def _check_collateral(data, loan, item=None):
    """Product rules for a collateral item: required/unique built-in fields + custom fields.
    Returns (custom field values, the item's own type — LoanProductCategory or None)."""
    from rest_framework.exceptions import ValidationError
    from loans.services.custom_fields import check_collateral, resolve_category
    ctype = data.get("type") or (item.type if item else None) or loan.loan_product.collateral_type or "other"
    category = item.category if item else None
    given = data.get("category")
    if "category" in data and str(given or "") != str(category.pk if category else ""):
        category = None
        if given:
            category, error = resolve_category(loan.loan_product, given)
            if error:
                raise ValidationError({"category": error})
    if ctype != loan.loan_product.collateral_type:
        category = None
    # Edits check only what they change (imported items may lack fields a new one needs).
    custom, errors = check_collateral(data, ctype, loan.loan_product, partial=item is not None,
                                      category=category or loan.product_category,
                                      exclude_collateral_id=item.pk if item else None)
    if errors:
        raise ValidationError(errors)
    if item is None:
        return custom, category
    given = data.get("custom_fields") or {}
    merged = {**(item.custom_fields or {}), **custom}
    return {k: v for k, v in merged.items() if not (k in given and given[k] in (None, ""))}, category


def create_collateral(loan, data):
    """A loan's collateral from application data (already checked)."""
    s = LoanCollateralSerializer(data={**data, "type": data.get("type") or loan.loan_product.collateral_type or "other"})
    s.is_valid(raise_exception=True)
    return s.save(loan=loan, custom_fields=data.get("custom_fields") or {}, category_id=data.get("category") or None)


def _loan(request, view, pk):
    loan = get_object_or_404(LoanApplication.objects.select_related("applicant"), pk=pk)
    if not CanViewLoan().has_object_permission(request, view, loan):
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied("You can't view this loan.")
    return loan


class LoanNoteListCreateView(APIView):
    permission_classes = [IsAuthenticated, can("loans", GET="view", POST="change")]

    def get(self, request, pk):
        loan = _loan(request, self, pk)
        notes = loan.notes.select_related("author", "loan")
        return Response(LoanNoteSerializer(notes, many=True).data)

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        s = LoanNoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        note = s.save(loan=loan, member=loan.applicant, author=request.user.tenant_profile)
        return Response(LoanNoteSerializer(note).data, status=status.HTTP_201_CREATED)


class MemberNoteListCreateView(APIView):
    permission_classes = [IsAuthenticated, can("members", GET="view", POST="change")]

    def _member(self, request, member_id):
        from members.models import Member
        from settings.models.tenant_features import TenantFeatures
        member = get_object_or_404(Member.objects.select_related("tenant_user"), pk=member_id)
        me = request.user.tenant_profile
        # Same branch rule as the client list (BranchScopedQuerysetMixin).
        if (me.role != "business_admin" and TenantFeatures.for_tenant().is_enabled("multi_branch")
                and member.branch_id != me.branch_id):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("This client is in another branch.")
        return member

    def get(self, request, member_id):
        member = self._member(request, member_id)
        notes = member.notes.select_related("author", "loan")
        return Response(LoanNoteSerializer(notes, many=True).data)

    def post(self, request, member_id):
        member = self._member(request, member_id)
        s = LoanNoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        note = s.save(member=member, author=request.user.tenant_profile)
        return Response(LoanNoteSerializer(note).data, status=status.HTTP_201_CREATED)


class LoanCollateralListCreateView(APIView):
    permission_classes = [IsAuthenticated, can("loans", GET="view", POST="change")]

    def get(self, request, pk):
        loan = _loan(request, self, pk)
        return Response(LoanCollateralSerializer(loan.collateral.all(), many=True).data)

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        custom, category = _check_collateral(request.data, loan)
        s = LoanCollateralSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        item = s.save(loan=loan, custom_fields=custom, category=category)
        return Response(LoanCollateralSerializer(item).data, status=status.HTTP_201_CREATED)


class LoanCollateralDetailView(APIView):
    permission_classes = [IsAuthenticated, can("loans", PATCH="change", DELETE="change")]

    def _item(self, request, pk, cid):
        loan = _loan(request, self, pk)
        return get_object_or_404(LoanCollateral, pk=cid, loan=loan)

    def patch(self, request, pk, cid):
        item = self._item(request, pk, cid)
        if request.data.get("custody") == LoanCollateral.Custody.RELEASED and item.custody != LoanCollateral.Custody.RELEASED:
            from loans.services.action_approval import Kind, hold_if_required
            held = hold_if_required(request, Kind.COLLATERAL_RELEASE, loan=item.loan, object_id=item.pk,
                                    summary=f"{item.loan.application_ref}: release {item.name} to the client.")
            if held:
                return held
        custom, category = _check_collateral(request.data, item.loan, item)
        s = LoanCollateralSerializer(item, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save(custom_fields=custom, category=category)
        return Response(LoanCollateralSerializer(item).data)

    def delete(self, request, pk, cid):
        self._item(request, pk, cid).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Documents ─────────────────────────────────────────────────────────────────
#   GET/POST  /api/v1/loans/loan-applications/<pk>/documents/     (multipart: file, title, category, collateral)
#   GET/POST  /api/v1/members/<member_id>/files/                  (all of a client's documents)
#   GET       /api/v1/loans/documents/<doc_id>/download/
#   DELETE    /api/v1/loans/documents/<doc_id>/

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


class LoanDocumentSerializer(serializers.ModelSerializer):
    loan_ref        = serializers.CharField(source="loan.application_ref", read_only=True, default=None)
    collateral_name = serializers.CharField(source="collateral.name", read_only=True, default=None)
    uploaded_by     = serializers.SerializerMethodField()
    download_url    = serializers.SerializerMethodField()

    class Meta:
        model = LoanDocument
        fields = ["id", "loan", "loan_ref", "collateral", "collateral_name", "title", "category", "original_name",
                  "size", "uploaded_by", "uploaded_at", "imported_from", "download_url"]
        read_only_fields = fields

    def get_uploaded_by(self, obj):
        if obj.uploaded_by_id:
            return f"{obj.uploaded_by.first_name} {obj.uploaded_by.last_name}".strip()
        return f"Imported from {obj.imported_from}" if obj.imported_from else ""

    def get_download_url(self, obj):
        return f"/api/v1/loans/documents/{obj.pk}/download/"


def save_document(*, member, upload, loan=None, collateral=None, title="", category="other", uploaded_by=None,
                  imported_from="", source_path=""):
    """Validate and store one uploaded file; raises serializers.ValidationError."""
    import os
    from loans.models.loan_document import DOCUMENT_EXTENSIONS
    ext = os.path.splitext(upload.name)[1].lower().lstrip(".")
    if ext not in DOCUMENT_EXTENSIONS:
        raise serializers.ValidationError(f"{upload.name}: .{ext} files aren't accepted "
                                          f"({', '.join(DOCUMENT_EXTENSIONS)}).")
    if upload.size > MAX_DOCUMENT_BYTES:
        raise serializers.ValidationError(f"{upload.name}: larger than 10 MB.")
    if category not in LoanDocument.Category.values:
        category = LoanDocument.Category.OTHER
    doc = LoanDocument(member=member, loan=loan, collateral=collateral, title=(title or "")[:200],
                       category=category, original_name=os.path.basename(upload.name)[:255], size=upload.size,
                       uploaded_by=uploaded_by, imported_from=imported_from, source_path=source_path[:500])
    doc.file.save(os.path.basename(upload.name), upload, save=False)
    doc.save()
    return doc


class LoanDocumentListCreateView(APIView):
    permission_classes = [IsAuthenticated, can("loans", GET="view", POST="change")]

    def get(self, request, pk):
        loan = _loan(request, self, pk)
        docs = loan.documents.select_related("loan", "collateral", "uploaded_by")
        return Response(LoanDocumentSerializer(docs, many=True).data)

    def post(self, request, pk):
        loan = _loan(request, self, pk)
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"detail": "Choose a file."}, status=status.HTTP_400_BAD_REQUEST)
        collateral = None
        if request.data.get("collateral"):
            collateral = get_object_or_404(LoanCollateral, pk=request.data["collateral"], loan=loan)
        doc = save_document(member=loan.applicant, loan=loan, collateral=collateral, upload=upload,
                            title=request.data.get("title", ""), category=request.data.get("category", "other"),
                            uploaded_by=request.user.tenant_profile)
        return Response(LoanDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class MemberDocumentListCreateView(MemberNoteListCreateView):

    def get(self, request, member_id):
        member = self._member(request, member_id)
        docs = member.documents.select_related("loan", "collateral", "uploaded_by")
        return Response(LoanDocumentSerializer(docs, many=True).data)

    def post(self, request, member_id):
        member = self._member(request, member_id)
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"detail": "Choose a file."}, status=status.HTTP_400_BAD_REQUEST)
        doc = save_document(member=member, upload=upload, title=request.data.get("title", ""),
                            category=request.data.get("category", "other"), uploaded_by=request.user.tenant_profile)
        return Response(LoanDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class LoanDocumentDetailView(APIView):
    permission_classes = [IsAuthenticated, can("members", GET="view", DELETE="change")]

    def _doc(self, request, doc_id):
        doc = get_object_or_404(LoanDocument.objects.select_related("loan", "member"), pk=doc_id)
        if doc.loan_id:
            _loan(request, self, doc.loan_id)
        else:
            MemberNoteListCreateView()._member(request, doc.member_id)
        return doc

    def get(self, request, doc_id):
        from members.api.views.secure_document import _stream_field_file
        doc = self._doc(request, doc_id)
        response = _stream_field_file(doc.file)
        response["Content-Disposition"] = f'inline; filename="{doc.original_name or "document"}"'
        return response

    def delete(self, request, doc_id):
        doc = self._doc(request, doc_id)
        doc.file.delete(save=False)
        doc.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
