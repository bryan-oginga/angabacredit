import os
import uuid
from django.db import models, connection
from django.core.validators import FileExtensionValidator
from members.models import Member
from members.models.member_gaurantor import MemberGuarantor
from .loan_application import LoanApplication
from lendpoint.storage_paths import tenant_prefixed_path


def loan_guarantor_upload_path(instance, filename):
    schema = connection.schema_name
    ext    = os.path.splitext(filename)[1]
    return tenant_prefixed_path(schema, "loans", "guarantors", f"{uuid.uuid4()}{ext}")


class LoanGuarantor(models.Model):
    """
    A guarantor attached to a specific loan application.
    A loan can have multiple guarantors.

    member_guarantor — set when the loan officer picked a pre-registered
    guarantor from the member's profile instead of typing a new one.
    The form fields (full_name, phone_number, etc.) are still populated
    from that record so the data is self-contained on the loan.
    """

    loan_application = models.ForeignKey(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name="guarantors",
        null=True,
        blank=True,
    )

    # Optional link to an existing member acting as guarantor
    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="guaranteed_loans",
    )

    # Optional back-reference to the member's registered guarantor
    # (populated when loan officer used "Use Registered Guarantor" picker)
    member_guarantor = models.ForeignKey(
        MemberGuarantor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loan_guarantor_entries",
        help_text="Set when this guarantor was selected from the client's registered guarantors.",
    )

    # ── Personal details ──────────────────────────────────────────────────────
    full_name    = models.CharField(max_length=100, null=True, blank=True)
    phone_number = models.CharField(max_length=15,  null=True, blank=True)
    alt_phone    = models.CharField(max_length=20, blank=True, default="")
    email        = models.EmailField(null=True, blank=True)
    national_id  = models.CharField(max_length=30,  null=True, blank=True)
    business_name = models.CharField(max_length=200, blank=True, default="")
    custom_fields = models.JSONField(default=dict, blank=True)

    guaranteed_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
    )

    is_active = models.BooleanField(default=True)

    # ── Supporting documents ──────────────────────────────────────────────────
    id_document = models.FileField(
        null=True, blank=True,
        upload_to=loan_guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="Guarantor's ID, passport, or government-issued ID.",
    )
    photo = models.ImageField(null=True, blank=True, upload_to=loan_guarantor_upload_path)
    secondary_document = models.FileField(
        null=True, blank=True,
        upload_to=loan_guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="Business asset, property photo, logbook, title deed, etc.",
    )
    other_document = models.FileField(
        null=True, blank=True,
        upload_to=loan_guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="Any other supporting document.",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Loan Guarantor"
        verbose_name_plural = "Loan Guarantors"
        ordering            = ["-created_at"]

    def __str__(self):
        return f"{self.full_name or 'Guarantor'} — Loan {self.loan_application_id}"