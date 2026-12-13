from django.db import models

from .member import tenant_upload_path

RELATIONSHIP_CHOICES = [
    ("Spouse",  "Spouse"),
    ("Parent",  "Parent"),
    ("Child",   "Child"),
    ("Sibling", "Sibling"),
    ("Friend",  "Friend"),
    ("Other",   "Other"),
]


class MemberNextOfKin(models.Model):
    """
    A next-of-kin contact for a member. Pure data record — no TenantUser / login.
    A member may have multiple next-of-kin entries; the first one added is
    treated as primary via is_primary, mirroring MemberGuarantor.
    """

    member = models.ForeignKey(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="next_of_kin"
    )

    full_name = models.CharField(max_length=150)
    relationship = models.CharField(max_length=50, choices=RELATIONSHIP_CHOICES, blank=True, default="")
    phone_number = models.CharField(max_length=20)
    alt_phone = models.CharField(max_length=20, blank=True, default="")
    photo = models.ImageField(null=True, blank=True, upload_to=tenant_upload_path)
    address = models.CharField(max_length=255, null=True, blank=True)

    is_primary = models.BooleanField(
        default=False,
        help_text="True for the primary / first next-of-kin on the account.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_primary", "created_at"]
        indexes = [
            models.Index(fields=["member"], name="next_of_kin_member_idx"),
        ]

    def __str__(self):
        return f"Next of Kin {self.full_name} → {self.member}"

    def save(self, *args, **kwargs):
        """
        If this is the first next-of-kin for the member, mark it primary
        automatically. If explicitly set to primary, demote all others.
        """
        if self.is_primary:
            MemberNextOfKin.objects.filter(
                member=self.member, is_primary=True
            ).exclude(pk=self.pk).update(is_primary=False)
        elif not self.pk:
            if not MemberNextOfKin.objects.filter(
                member=self.member, is_primary=True
            ).exists():
                self.is_primary = True

        super().save(*args, **kwargs)
