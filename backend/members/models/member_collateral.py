# members/models/member_collateral.py

import os
import uuid
from django.db import models, connection
from django.core.validators import FileExtensionValidator

from lendpoint.storage_paths import tenant_prefixed_path


# Old photo categories → loans.CollateralType keys (migration 0025 moved them over).
LEGACY_CATEGORY_TYPES = {
    "property": "land", "title_deed": "land", "business_asset": "business",
}


def collateral_photo_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "collaterals", unique_name)


class MemberCollateral(models.Model):
    """
    An asset the client offers as security, recorded on their profile (Register
    Client → Collaterals): its type (loans.CollateralType — built-in or the
    lender's own), what it's worth, where it is now, and the type's fields.
    Photos are CollateralPhoto rows linked to it.

    Loan collateral (loans.LoanCollateral) is the item pledged to one loan; this
    is the client's own register of what they have.
    """

    class Status(models.TextChoices):
        WITH_BORROWER = "with_borrower", "With the borrower"
        HELD          = "held",          "Held by us"
        RELEASED      = "released",      "Released to the borrower"
        REPOSSESSED   = "repossessed",   "Repossessed"
        SOLD          = "sold",          "Sold"

    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="collateral_items")
    type   = models.CharField(max_length=20, default="other")
    name   = models.CharField(max_length=200)
    serial_number     = models.CharField(max_length=100, blank=True, default="")
    value_new         = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    value_second_hand = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    forced_sale_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    status    = models.CharField(max_length=20, choices=Status.choices, default=Status.WITH_BORROWER)
    condition = models.CharField(max_length=50, blank=True, default="")
    description = models.TextField(blank=True, default="")
    # The type's built-in fields (registration_number, logbook_number… — the
    # same keys as LoanCollateral's columns) and the lender's custom fields.
    details       = models.JSONField(default=dict, blank=True)
    custom_fields = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.name} ({self.member_id})"

    def get_type_display(self):
        from loans.models import CollateralType
        return CollateralType.label_for(self.type)


class CollateralPhoto(models.Model):
    member = models.ForeignKey(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="collateral_photos",
    )
    item = models.ForeignKey(
        MemberCollateral,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="photos",
    )
    # loans.CollateralType key — the item's type when the photo belongs to one.
    category = models.CharField(
        max_length=50,
        default='other',
    )
    photo = models.ImageField(
        upload_to=collateral_photo_path,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png"])],
    )
    caption = models.CharField(
        max_length=200,
        null=True,
        blank=True,
        help_text="e.g. 'Front view of Toyota Vitz' or 'Title deed page 1'"
    )
    uploaded_by = models.ForeignKey(
        "tenant_accounts.TenantUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_collaterals",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "uploaded_at"]
        verbose_name        = "Collateral Photo"
        verbose_name_plural = "Collateral Photos"

    def __str__(self):
        return f"{self.member.membership_number} — {self.get_category_display()}"

    def get_category_display(self):
        from loans.models import CollateralType
        return CollateralType.label_for(LEGACY_CATEGORY_TYPES.get(self.category, self.category))