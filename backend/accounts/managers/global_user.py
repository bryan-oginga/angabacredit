from django.contrib.auth.models import BaseUserManager
from django.db import transaction
from django_tenants.utils import get_public_schema_name
import logging

logger = logging.getLogger(__name__)


class GlobalUserManager(BaseUserManager):
    """
    Auth user manager.
    Public schema: superadmin / platform staff.
    Tenant schemas: business users (same model, different schema instance).
    No tenant_id needed — schema IS the tenant boundary.
    """

    @transaction.atomic
    def create_user(self, email=None, password=None, **extra_fields):
        # Email is optional — phone is the real identity key (see
        # GlobalUser model docstring). normalize_email("") would store an
        # empty string, which collides under the unique constraint, so
        # falsy email is stored as None instead.
        email = self.normalize_email(email) if email else None
        extra_fields.setdefault("is_active", True)

        user = self.model(email=email, **extra_fields)

        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()

        user.full_clean()
        user.save(using=self._db)
        return user

    # ── Django required for createsuperuser ──────────────────────────
    def create_superuser(self, email, password, **extra_fields):
        extra_fields["user_category"] = "super_admin"
        # is_staff / is_superuser set automatically in GlobalUser.save()
        return self.create_user(email, password, **extra_fields)

    # ── Platform (public schema only) ────────────────────────────────
    def create_super_admin(self, email, password, **extra_fields):
        extra_fields["user_category"] = "super_admin"
        return self.create_user(email, password, **extra_fields)

    def create_platform_staff(self, email, password, **extra_fields):
        extra_fields["user_category"] = "platform_staff"
        return self.create_user(email, password, **extra_fields)

    # ── Tenant users (called from TenantUserManager, runs in tenant schema) ──
    def create_tenant_user(
        self,
        *,
        email,
        phone_number,
        user_category,
        first_name=None,
        last_name=None,
        password=None,
        **extra_fields,
    ):
        """
        Called while schema is already set to the tenant.
        Creates the auth user IN the current tenant schema, scoped
        exclusively to it via tenant_schema.
        """
        from django.db import connection

        valid_categories = {
            "business_admin",
            "business_staff",
            "business_member",
            "business_investor",
        }
        if user_category not in valid_categories:
            raise ValueError(f"Invalid tenant user category: {user_category}")

        extra_fields.setdefault("tenant_schema", connection.schema_name)

        # Members are phone-first: email is optional and may be None —
        # email is now nullable, so no placeholder is needed to satisfy
        # the unique constraint.
        return self.create_user(
            email=email,
            password=password,
            phone_number=phone_number,
            user_category=user_category,
            first_name=first_name,
            last_name=last_name,
            **extra_fields,
        )

    def find_candidates_for_identity_login(self, identifier):
        """
        Every tenant-scoped account matching this email or phone, across
        ALL tenants — for the mobile app's IdentityLoginView, which has no
        subdomain to tell it the schema. GlobalUser is a shared (public
        schema) table, so no connection.set_tenant() is needed first.

        Returns a queryset, not .first(): the caller must tell apart zero,
        one, and several matches (the same phone registered independently
        with two lenders). Platform-level rows (tenant_schema NULL) are
        excluded — super-admins log in on their own known schema.

        Phones are normalized (0712…, 712…, 254712… → +254712…) so members
        can type their number the way they're used to.
        """
        from django.db.models import Q
        from members.utils.normalize_phone import normalize_phone

        identifier = (identifier or "").strip()
        if "@" in identifier:
            match = Q(email__iexact=identifier)
        else:
            phones = {identifier}
            normalized = normalize_phone(identifier)
            if not normalized.startswith("Invalid"):
                phones.add(normalized)
            match = Q(phone_number__in=phones)

        return self.filter(match, tenant_schema__isnull=False)

    # ── Login resolution (schema-aware) ──────────────────────────────
    def get_for_login(self, *, email=None, phone_number=None, schema_name):
        """
        Resolves exactly one GlobalUser for login, scoped to schema_name.
        Uses .filter().first() everywhere so a transitional/legacy data
        state can never raise MultipleObjectsReturned.

        Public schema: only the platform pool (tenant_schema NULL) is
        eligible. Tenant schema: prefer a row scoped to this tenant, but
        fall back to a not-yet-forked legacy row (tenant_schema NULL)
        if it's either a platform-level account (super_admin/
        platform_staff — never tenant-scoped, must be able to log in
        from any schema context) or already has a tenant_profile in
        this schema (accounts created under the old shared-identity
        regime keep working).
        """
        # Emails match whatever the case: staff typed in capitals at sign-up
        # (SARAH@…) could never log in with the lowercase address they use.
        lookup = {"email__iexact": email.strip()} if email else {"phone_number": phone_number}

        if schema_name == get_public_schema_name():
            return self.filter(tenant_schema__isnull=True, **lookup).first()

        scoped = self.filter(tenant_schema=schema_name, **lookup).first()
        if scoped:
            return scoped

        from tenant_accounts.models import TenantUser

        legacy = self.filter(tenant_schema__isnull=True, **lookup).first()
        if legacy and (legacy.is_global_user or TenantUser.objects.filter(user=legacy).exists()):
            return legacy
        return None