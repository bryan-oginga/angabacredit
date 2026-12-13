"""
SECURITY_AUDIT.md #10: Member KYC documents (national ID scans, financial
statements, business licence/KRA PIN) and guarantor ID documents were
returned to the frontend as raw, permanent, unauthenticated Cloudinary
URLs — anyone who ever obtained one of those links (a log line, browser
history, a forwarded screenshot) had permanent access, no login required.

Real Cloudinary signed/expiring URLs need "Strict token authentication"
enabled on the Cloudinary account dashboard (a separate secret this
session has no access to) — so instead, these views proxy the document
through the same auth/permission system as everything else: the frontend
never sees a Cloudinary URL at all, only a URL to one of these views,
which checks permission fresh on every request and streams the bytes back
itself. No TTL to pick, no backfill needed — this covers every existing
document immediately, not just new uploads.
"""
import logging
import mimetypes

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.members import CanViewMembers

logger = logging.getLogger("members")

# Only these field names may be requested — never trust the URL's field
# name directly as an attribute lookup.
_MEMBER_DOCUMENT_FIELDS = {
    "identification_document",
    "id_document_front",
    "id_document_back",
    "financial_statement",
    "business_licence",
    "kra_pin",
    "business_other",
    "house_photo",
}

_GUARANTOR_DOCUMENT_FIELDS = {
    "id_document",
    "secondary_document",
    "other_document",
}


def _sniff_content_type(field_file):
    """Cloudinary-stored filenames often lack a recognizable extension, so
    mimetypes.guess_type() misses and everything falls back to
    application/octet-stream — which browsers can never inline-render,
    forcing a download regardless of Content-Disposition. Sniff the magic
    bytes for the document types this app actually stores (PDF/images)."""
    head = field_file.read(12)
    field_file.seek(0)
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:3] == b"GIF":
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def _stream_field_file(field_file):
    """
    field_file.open() calls the storage backend's _open(), which for
    Cloudinary-backed fields (MediaCloudinaryStorage._open) fetches the
    bytes from Cloudinary server-to-server and hands back a ContentFile —
    the browser never talks to Cloudinary directly.
    """
    field_file.open("rb")
    content_type, _ = mimetypes.guess_type(field_file.name)
    content_type = content_type or _sniff_content_type(field_file) or "application/octet-stream"
    filename = field_file.name.rsplit("/", 1)[-1]
    response = FileResponse(
        field_file, content_type=content_type,
    )
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


def _scoped_members(request):
    """Clients this staffer may open — same scope as the client list (branch
    staff: their branch; field agents: the clients they registered)."""
    from members.models import Member
    from lendpoint.common.scoping import scope_to_branch
    return scope_to_branch(Member.objects.all(), getattr(request.user, "tenant_profile", None),
                           "tenant_user__branch", None, "registered_by")


class MemberDocumentView(APIView):
    """GET /api/v1/members/<member_id>/documents/<field_name>/"""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewMembers]

    def get(self, request, member_id, field_name):
        from members.models import Member

        if field_name not in _MEMBER_DOCUMENT_FIELDS:
            raise Http404

        member = get_object_or_404(_scoped_members(request), id=member_id)
        field_file = getattr(member, field_name, None)
        if not field_file:
            raise Http404

        logger.info(
            "[MemberDocument] user=%s served field=%s for member_id=%s",
            request.user.pk, field_name, member_id,
        )
        return _stream_field_file(field_file)


class NextOfKinPhotoView(APIView):
    """GET /api/v1/members/next-of-kin/<kin_id>/photo/"""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewMembers]

    def get(self, request, kin_id):
        from members.models.member_next_of_kin import MemberNextOfKin

        kin = get_object_or_404(MemberNextOfKin, id=kin_id, member__in=_scoped_members(request))
        if not kin.photo:
            raise Http404
        logger.info("[MemberDocument] user=%s served photo of next_of_kin_id=%s", request.user.pk, kin_id)
        return _stream_field_file(kin.photo)


class MemberGuarantorDocumentView(APIView):
    """GET /api/v1/members/guarantors/<guarantor_id>/documents/<field_name>/"""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanViewMembers]

    def get(self, request, guarantor_id, field_name):
        from members.models.member_gaurantor import MemberGuarantor

        if field_name not in _GUARANTOR_DOCUMENT_FIELDS:
            raise Http404

        guarantor = get_object_or_404(MemberGuarantor, id=guarantor_id, member__in=_scoped_members(request))
        field_file = getattr(guarantor, field_name, None)
        if not field_file:
            raise Http404

        logger.info(
            "[MemberDocument] user=%s served guarantor field=%s for guarantor_id=%s",
            request.user.pk, field_name, guarantor_id,
        )
        return _stream_field_file(field_file)
