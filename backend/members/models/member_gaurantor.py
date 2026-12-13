import os
import uuid
from django.db import models, connection
from django.core.validators import FileExtensionValidator

from lendpoint.storage_paths import tenant_prefixed_path


def guarantor_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "members", "guarantors", unique_name)


RELATIONSHIP_CHOICES = [
    ("Spouse",  "Spouse"),
    ("Parent",  "Parent"),
    ("Child",   "Child"),
    ("Sibling", "Sibling"),
    ("Friend",  "Friend"),
    ("Colleague", "Colleague"),
    ("Other",   "Other"),
]


class MemberGuarantor(models.Model):
    """
    A guarantor for a member. Pure data record — no TenantUser / login.
    A member may have multiple guarantors (ForeignKey, no hard cap).
    The first guarantor added is treated as primary via is_primary flag.
    """

    member = models.ForeignKey(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="guarantors",
    )

    # ── Personal details ──────────────────────────────────────────────────────
    full_name    = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20, blank=True, default="")
    relationship = models.CharField(
        max_length=50,
        choices=RELATIONSHIP_CHOICES,
        blank=True,
        default="",
    )
    id_number = models.CharField(max_length=30, blank=True, default="")
    address   = models.CharField(max_length=255, blank=True, default="")

    is_primary = models.BooleanField(
        default=False,
        help_text="True for the primary / first guarantor on the account.",
    )

    # ── Documents ─────────────────────────────────────────────────────────────
    id_document = models.FileField(
        null=True, blank=True,
        upload_to=guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="National ID, passport or any government-issued ID.",
    )
    secondary_document = models.FileField(
        null=True, blank=True,
        upload_to=guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="Business photo, household item photo, logbook, etc.",
    )
    other_document = models.FileField(
        null=True, blank=True,
        upload_to=guarantor_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
        help_text="Any other supporting document.",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_primary", "created_at"]
        indexes = [
            models.Index(fields=["member"], name="guarantor_member_idx"),
        ]

    def __str__(self):
        return f"Guarantor {self.full_name} → {self.member}"

    # ── Helpers ───────────────────────────────────────────────────────────────

    def save(self, *args, **kwargs):
        """
        If this is the first guarantor for the member, mark it primary
        automatically. If explicitly set to primary, demote all others.
        """
        if self.is_primary:
            # Demote any other primary guarantors for this member
            MemberGuarantor.objects.filter(
                member=self.member, is_primary=True
            ).exclude(pk=self.pk).update(is_primary=False)

        elif not self.pk:
            # New record, no primary set yet — make it primary if none exist
            if not MemberGuarantor.objects.filter(
                member=self.member, is_primary=True
            ).exists():
                self.is_primary = True

        super().save(*args, **kwargs)