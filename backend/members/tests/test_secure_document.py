"""
Regression coverage for SECURITY_AUDIT.md #10: Member KYC documents
(identification_document, financial_statement, business_licence, kra_pin,
business_other) and guarantor ID documents were returned to the frontend
as raw, permanent, unauthenticated Cloudinary URLs. Fixed by proxying
through members/api/views/secure_document.py, which checks the same
permission as viewing the member at all, on every request, and streams
the bytes back itself — the frontend never sees a Cloudinary URL.

Storage's _open() (which normally does a real HTTP GET to Cloudinary) is
mocked throughout — no real Cloudinary network calls in tests, and the
fake file paths used here don't exist there anyway.
"""
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase
from members.models import Member


class SecureMemberDocumentTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Doc", phone_number="+254700000080",
            email="staff.doc@example.com", password="TestPass123!",
        )
        self.borrower_tenant_user = TenantUser.objects.create_member(
            first_name="Doc", last_name="Owner", phone_number="+254700000081",
        )
        self.member = Member.objects.create(
            tenant_user=self.borrower_tenant_user,
            credit_score=90, loan_limit=Decimal("100000.00"), is_activated=True,
        )
        # Simulate an already-uploaded document without a real Cloudinary
        # round-trip: just set the stored path directly.
        Member.objects.filter(pk=self.member.pk).update(
            identification_document="tenant/members/fake-id.pdf",
        )
        self.member.refresh_from_db()

        # TenantJWTAuthentication 401s a member token with no enabled WEB
        # channel before permissions are even checked — see insights/tests.py.
        from members.models.member_access_channel import MemberAccessChannel, AccessChannel
        MemberAccessChannel.objects.create(
            member=self.member, channel=AccessChannel.WEB, is_enabled=True,
        )

    def _token_for(self, tenant_user):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _get(self, path, tenant_user=None):
        headers = {"HTTP_X_TENANT": self.schema, "HTTP_HOST": "localhost"}
        if tenant_user is not None:
            headers["HTTP_AUTHORIZATION"] = f"Bearer {self._token_for(tenant_user)}"
        return Client().get(path, **headers)

    def test_anonymous_cannot_fetch_document(self):
        response = self._get(f"/api/v1/members/{self.member.pk}/documents/identification_document/")
        self.assertEqual(response.status_code, 401)

    def test_non_staff_member_cannot_fetch_document(self):
        response = self._get(
            f"/api/v1/members/{self.member.pk}/documents/identification_document/",
            tenant_user=self.borrower_tenant_user,
        )
        self.assertEqual(response.status_code, 403)

    def test_unknown_field_name_is_rejected(self):
        """Never trust the URL's field name as a direct attribute lookup."""
        response = self._get(
            f"/api/v1/members/{self.member.pk}/documents/__class__/", tenant_user=self.admin,
        )
        self.assertEqual(response.status_code, 404)

    def test_missing_document_is_404(self):
        response = self._get(
            f"/api/v1/members/{self.member.pk}/documents/financial_statement/", tenant_user=self.admin,
        )
        self.assertEqual(response.status_code, 404)

    def test_authorized_staff_gets_the_actual_bytes(self):
        with patch(
            "cloudinary_storage.storage.MediaCloudinaryStorage._open",
            return_value=ContentFile(b"%PDF-fake-content", name="fake-id.pdf"),
        ):
            response = self._get(
                f"/api/v1/members/{self.member.pk}/documents/identification_document/",
                tenant_user=self.admin,
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-fake-content")

    def test_member_serializer_returns_proxy_url_not_cloudinary_url(self):
        from members.api.serializers.member_detail_serializer import MemberDetailSerializer

        serializer = MemberDetailSerializer(self.member, context={"request": None})
        url = serializer.data["identification_document"]
        self.assertIn(f"/api/v1/members/{self.member.pk}/documents/identification_document/", url)
        self.assertNotIn("cloudinary.com", url)
