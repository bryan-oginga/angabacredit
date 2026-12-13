# staff/models/staff.py

import uuid
from django.db import models
from tenant_accounts.models.tenant_user import TenantUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from tenant_accounts.models.tenant_user import tenant_staff_upload_path
from cloudinary.models import CloudinaryField


def generate_employee_id():
    """Generate a unique employee ID (EMP-XXXXXX)."""
    return f"EMP-{uuid.uuid4().hex[:6].upper()}"


class Staff(models.Model):
    """
    Staff profile for tenant organizations.
    Extends TenantUser for staff roles (owner, branch_manager, loan_officer, auditor).
    """
    tenant_user = models.OneToOneField(
        TenantUser,
        on_delete=models.CASCADE,
        related_name="staff_profile",
        editable=False,
    )

    employee_id = models.CharField(
        max_length=20,
        unique=True,
        default=generate_employee_id,
        editable=False,
        db_index=True,
    )

    # ---- Staff-specific business fields ----
    job_title = models.CharField(max_length=100)
    department = models.CharField(max_length=100, blank=True)
    date_joined = models.DateField(auto_now_add=True)

    # ---- Identity (KYC for staff) ----
    id_number = models.CharField(max_length=30, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    town = models.CharField(max_length=100, blank=True, default="")
    landmark = models.CharField(max_length=150, blank=True, default="", help_text="Nearest landmark, to help find them.")
    # Home address in the country's levels, as on clients (members.services.address_levels):
    # Uganda's district down to village / cell.
    district = models.CharField(max_length=100, blank=True, default="")
    county = models.CharField(max_length=100, blank=True, default="")
    sub_county = models.CharField(max_length=100, blank=True, default="")
    parish = models.CharField(max_length=100, blank=True, default="")
    village = models.CharField(max_length=100, blank=True, default="")

    # File uploads
    profile_picture = CloudinaryField(
        "profile_picture",
        null=True,
        blank=True,
        help_text="Profile picture for staff.",
    )
    id_document_front = models.FileField(
        null=True, blank=True, upload_to=tenant_staff_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    id_document_back = models.FileField(
        null=True, blank=True, upload_to=tenant_staff_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )

    is_suspended = models.BooleanField(
        default=False,
        help_text="Temporarily disables staff access without deleting account."
    )

    class Meta:
        ordering = ["tenant_user__first_name", "tenant_user__last_name"]
        indexes = [
            models.Index(fields=["employee_id"]),
        ]

    def clean(self):
        NON_STAFF_ROLES = {"member"} 
        if self.tenant_user.role in NON_STAFF_ROLES:
            raise ValidationError("Only staff TenantUsers can have a Staff profile.")
        
    def save(self, *args, **kwargs):
        # File types are checked when a file is uploaded, not on every later
        # save: the storage keeps uploads without their extension
        # ("…/staff/<uuid>_fca7li"), so re-validating a stored file failed
        # and made the staff member uneditable — suspend/unsuspend included
        # (Basiima, 2026-12-02).
        stored = [
            f.name for f in self._meta.fields
            if isinstance(f, models.FileField) and getattr(getattr(self, f.name), "_committed", False)
        ]
        self.full_clean(exclude=stored)
        super().save(*args, **kwargs)

    # ---- Proxy fields ----
    @property
    def first_name(self):
        return self.tenant_user.first_name

    @property
    def last_name(self):
        return self.tenant_user.last_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def email(self):
        return self.tenant_user.email  # ✅ CHANGED: Direct access, not via global_user

    @property
    def is_active(self):
        return self.tenant_user.is_active and not self.is_suspended

    @property
    def role(self):  # ✅ CHANGED: Renamed from user_type
        return self.tenant_user.role

    def __str__(self):
        return f"{self.employee_id} - {self.full_name}"