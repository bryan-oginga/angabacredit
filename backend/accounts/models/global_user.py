from django.db import models
from django.utils import timezone
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.exceptions import ValidationError
import logging
from accounts.managers.global_user import GlobalUserManager

logger = logging.getLogger(__name__)


class GlobalUser(AbstractBaseUser, PermissionsMixin):

    USER_CATEGORIES = (
        ("super_admin",      "Super Admin"),
        ("platform_staff",   "Platform Staff"),
        ("business_admin",   "Business Admin"),
        ("business_staff",   "Business Staff"),
        ("business_member",  "Member"),
        ("business_investor","Investor"),
    )

    # tenant_schema scopes uniqueness: NULL means a platform-level identity
    # (super_admin/platform_staff) or a not-yet-forked legacy row from the
    # old shared-identity regime; a schema name means this row is
    # exclusively owned by that tenant. The same phone/email is free to be
    # reused as an independent identity in a different tenant — see
    # Meta.constraints and TenantUserManager._create_auth_user.
    tenant_schema = models.CharField(max_length=63, null=True, blank=True, db_index=True)

    email         = models.EmailField(null=True, blank=True, db_index=True)
    phone_number  = models.CharField(max_length=15, blank=True, null=True, db_index=True)
    first_name    = models.CharField(max_length=30, blank=True, null=True)
    last_name     = models.CharField(max_length=30, blank=True, null=True)
    user_category = models.CharField(
        max_length=20,
        choices=USER_CATEGORIES,
        default="business_staff",
    )

    is_active    = models.BooleanField(default=True)
    is_staff     = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)

    is_phone_verified    = models.BooleanField(default=False)
    is_email_verified    = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=False)

    # Overrides PermissionsMixin.user_permissions only to drop the FK
    # constraint. auth is in both SHARED_APPS and TENANT_APPS, so each tenant
    # schema has its own auth_permission table, but this M2M table lives only
    # in public. TenantUserManager._assign_permissions runs inside the tenant
    # schema and stores *tenant* permission ids here (has_perm reads them back
    # against the tenant table too), so an FK to public.auth_permission
    # rejects any tenant id missing from public's (gappy) id sequence —
    # which broke every signup once tenant ids reached 329.
    user_permissions = models.ManyToManyField(
        "auth.Permission",
        verbose_name="user permissions",
        blank=True,
        help_text="Specific permissions for this user.",
        related_name="user_set",
        related_query_name="user",
        db_constraint=False,
    )

    date_joined = models.DateTimeField(default=timezone.now)
    last_login  = models.DateTimeField(null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    objects = GlobalUserManager()

    USERNAME_FIELD  = "email"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_schema", "email"],
                condition=models.Q(tenant_schema__isnull=False),
                name="globaluser_email_unique_per_tenant",
            ),
            models.UniqueConstraint(
                fields=["tenant_schema", "phone_number"],
                condition=models.Q(tenant_schema__isnull=False),
                name="globaluser_phone_unique_per_tenant",
            ),
            models.UniqueConstraint(
                fields=["email"],
                condition=models.Q(tenant_schema__isnull=True),
                name="globaluser_email_unique_platform",
            ),
            models.UniqueConstraint(
                fields=["phone_number"],
                condition=models.Q(tenant_schema__isnull=True),
                name="globaluser_phone_unique_platform",
            ),
        ]

    @property
    def is_global_user(self):
        return self.user_category in ("super_admin", "platform_staff")

    @property
    def is_tenant_user(self):
        return self.user_category.startswith("business_")

    @property
    def is_tenant_admin(self):
        return self.user_category == "business_admin"

    def uses_password_auth(self):
        return self.user_category in {
            "super_admin", "platform_staff",
            "business_admin", "business_staff", "business_member",
            "business_investor"
        }

    def uses_pin_auth(self):
        return self.user_category == "business_member"

    def clean(self):
        if self.is_tenant_user and not self.phone_number:
            raise ValidationError({"phone_number": "Required for tenant users"})

    def save(self, *args, **kwargs):
        if self.user_category == "super_admin":
            self.is_staff     = True
            self.is_superuser = True
        elif self.user_category == "platform_staff":
            self.is_staff     = True
            self.is_superuser = False
        else:
            self.is_staff     = False
            self.is_superuser = False
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.email} ({self.get_user_category_display()})"


# from accounts.managers.global_user import GlobalUserManager
# GlobalUser.add_to_class("objects", GlobalUserManager())