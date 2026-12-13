import os
import uuid

from django.core.validators import FileExtensionValidator
from django.db import models, connection

from lendpoint.storage_paths import tenant_prefixed_path


def org_document_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "org_documents", unique_name)


class OrgDocument(models.Model):
    CATEGORY_CHOICES = [
        ("registration_forms",   "Registration Forms"),
        ("terms_and_conditions", "Terms & Conditions"),
        ("employee_contracts",   "Employee Contracts"),
        ("policies",             "Policies"),
        ("other",                "Other"),
    ]

    title       = models.CharField(max_length=200)
    category    = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="other")
    description = models.TextField(blank=True)
    file        = models.FileField(
        upload_to=org_document_upload_path,
        validators=[FileExtensionValidator(["pdf"])],
    )
    uploaded_by = models.ForeignKey(
        "tenant_accounts.TenantUser", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="uploaded_org_documents",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "org_documents"
        ordering = ["category", "-created_at"]

    def __str__(self):
        return self.title
