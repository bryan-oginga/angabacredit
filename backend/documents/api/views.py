import logging

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.views import APIView

from documents.api.permissions import CanManageOrgDocuments, CanViewOrgDocuments
from documents.api.serializers import OrgDocumentSerializer
from documents.models import OrgDocument
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated

logger = logging.getLogger("documents")


class OrgDocumentListCreateView(ListCreateAPIView):
    serializer_class = OrgDocumentSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    # Org-wide documents (T&Cs, contracts, policy templates) are a small,
    # hand-curated set per tenant — not member/loan-scale data — so the
    # list is unpaginated and the frontend renders it in one shot.
    pagination_class = None

    def get_permissions(self):
        gate = CanManageOrgDocuments() if self.request.method == "POST" else CanViewOrgDocuments()
        return [IsAuthenticated(), HasTenantProfile(), gate]

    def get_queryset(self):
        qs = OrgDocument.objects.select_related("uploaded_by").all()
        category = self.request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(title__icontains=search)
        return qs

    def perform_create(self, serializer):
        serializer.save(uploaded_by=getattr(self.request, "tenant_user", None))
        logger.info(
            "[OrgDocument] user=%s uploaded document id=%s",
            self.request.user.pk, serializer.instance.pk,
        )


class OrgDocumentDetailView(RetrieveUpdateDestroyAPIView):
    queryset = OrgDocument.objects.select_related("uploaded_by").all()
    serializer_class = OrgDocumentSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        gate = CanViewOrgDocuments() if self.request.method == "GET" else CanManageOrgDocuments()
        return [IsAuthenticated(), HasTenantProfile(), gate]

    def perform_update(self, serializer):
        serializer.save()
        logger.info(
            "[OrgDocument] user=%s updated document id=%s",
            self.request.user.pk, serializer.instance.pk,
        )

    def perform_destroy(self, instance):
        logger.info("[OrgDocument] user=%s deleted document id=%s", self.request.user.pk, instance.pk)
        instance.file.delete(save=False)
        instance.delete()


def _stream_field_file(field_file):
    """Same server-side proxy pattern as members/api/views/secure_document.py —
    fetches the bytes from Cloudinary server-to-server so the browser never
    talks to Cloudinary directly, and permission is checked fresh on every
    request instead of baked into a permanent public URL."""
    field_file.open("rb")
    filename = field_file.name.rsplit("/", 1)[-1]
    # Every OrgDocument.file is validated to be a PDF at upload time (see
    # OrgDocument.file's FileExtensionValidator) — hardcode the type instead
    # of guessing from the stored filename. A wrong/missing Content-Type
    # (e.g. octet-stream) makes the browser treat the response as an opaque
    # download instead of rendering it inline, which is what "View"/"Print"
    # need to work.
    response = FileResponse(field_file, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


class OrgDocumentFileView(APIView):
    """GET /api/v1/documents/<id>/file/ — streams the PDF for viewing/printing."""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewOrgDocuments]

    def get(self, request, pk):
        doc = get_object_or_404(OrgDocument, pk=pk)
        if not doc.file:
            raise Http404
        return _stream_field_file(doc.file)
