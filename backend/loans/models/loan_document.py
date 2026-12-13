import os
import uuid

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import connection, models
from django.utils import timezone

from lendpoint.storage_paths import tenant_prefixed_path

DOCUMENT_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "gif", "webp", "txt", "csv", "doc", "docx", "xls", "xlsx"]


def document_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return tenant_prefixed_path(connection.schema_name, "client_documents", f"{uuid.uuid4()}{ext}")


def document_storage():
    """Cloudinary's default (image) storage rejects Word/Excel/text files — use its raw storage for these."""
    from django.core.files.storage import default_storage
    if "cloudinary" in settings.STORAGES["default"]["BACKEND"].lower():
        from cloudinary_storage.storage import RawMediaCloudinaryStorage
        return RawMediaCloudinaryStorage()
    return default_storage


class LoanDocument(models.Model):
    """
    A file kept on a client — on one of their loans, or on a loan's collateral
    (logbook scan, title deed, payslip, signed agreement…). Served only through
    the authenticated download view, never a public storage URL.
    """

    class Category(models.TextChoices):
        ID          = "id",          "ID / passport"
        AGREEMENT   = "agreement",   "Loan agreement"
        LOGBOOK     = "logbook",     "Logbook"
        TITLE_DEED  = "title_deed",  "Title deed"
        PAYSLIP     = "payslip",     "Payslip"
        STATEMENT   = "statement",   "Bank / M-Pesa statement"
        PHOTO       = "photo",       "Photo"
        OTHER       = "other",       "Other"

    member     = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="documents")
    loan       = models.ForeignKey("loans.LoanApplication", on_delete=models.CASCADE, null=True, blank=True,
                                   related_name="documents")
    collateral = models.ForeignKey("loans.LoanCollateral", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="documents")
    file = models.FileField(upload_to=document_path, storage=document_storage, max_length=255,
                            validators=[FileExtensionValidator(DOCUMENT_EXTENSIONS)])
    original_name = models.CharField(max_length=255, blank=True, default="")
    title       = models.CharField(max_length=200, blank=True, default="")
    category    = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    size        = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    # Migrated files: the source system and the path the file came from.
    imported_from = models.CharField(max_length=30, blank=True, default="")
    source_path   = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-uploaded_at", "-id"]
        indexes = [models.Index(fields=["member", "uploaded_at"]), models.Index(fields=["loan"])]

    def __str__(self):
        return self.title or self.original_name or f"Document {self.pk}"
