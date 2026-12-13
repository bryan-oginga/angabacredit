from django.urls import reverse
from rest_framework import serializers

from documents.models import OrgDocument


class OrgDocumentSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    uploaded_by_name  = serializers.SerializerMethodField()
    file_url          = serializers.SerializerMethodField()
    file_name         = serializers.SerializerMethodField()

    class Meta:
        model = OrgDocument
        fields = [
            "id", "title", "category", "category_display", "description",
            "file", "file_url", "file_name", "uploaded_by_name",
            "created_at", "updated_at",
        ]
        extra_kwargs = {"file": {"write_only": True}}

    def get_uploaded_by_name(self, obj):
        return obj.uploaded_by.full_name if obj.uploaded_by else None

    def get_file_url(self, obj):
        if not obj.file:
            return None
        # Proxy through an authenticated view instead of exposing Cloudinary's
        # raw, permanent, unauthenticated URL directly — same rationale as
        # members/api/views/secure_document.py (SECURITY_AUDIT.md #10).
        path = reverse("org-document-file", kwargs={"pk": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_file_name(self, obj):
        return obj.file.name.rsplit("/", 1)[-1] if obj.file else None
