from django.db import models, transaction, connection
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.apps import apps
import logging
from tenant_accounts.policy.role_policy import ROLE_POLICY

logger = logging.getLogger(__name__)


class TenantUserManager(models.Manager):

    # =====================================================
    # PUBLIC FACTORY METHODS
    # =====================================================
    def create_business_admin(self, **kwargs):
        return self._create_staff_user(role="business_admin", **kwargs)

    def create_credit_admin(self, **kwargs):
        return self._create_staff_user(role="credit_admin", **kwargs)

    def create_branch_manager(self, **kwargs):
        return self._create_staff_user(role="branch_manager", **kwargs)

    def create_loan_officer(self, **kwargs):
        return self._create_staff_user(role="loan_officer", **kwargs)

    def create_agent(self, **kwargs):
        return self._create_staff_user(role="agent", **kwargs)

    def create_auditor(self, **kwargs):
        return self._create_staff_user(role="auditor", **kwargs)

    def create_investor(self, **kwargs):
        return self._create_staff_user(role="investor", **kwargs)

    def create_member(self, **kwargs):
        return self._create_member_user(**kwargs)

    # =====================================================
    # CORE CREATION LOGIC
    # =====================================================
    @transaction.atomic
    def _create_staff_user(self, *, role, first_name, last_name, phone_number,
                           email=None, password=None, **extra_fields):
        # ✅ Staff always need an email — generate one if not provided
        # Normalize (strips whitespace) before it's used for BOTH the
        # GlobalUser and TenantUser rows — otherwise a pasted email with
        # stray whitespace ends up stored differently on each, and any
        # later lookup by user__email (e.g. the welcome-email task) fails
        # with TenantUser.DoesNotExist even though the row exists.
        email = (
            get_user_model().objects.normalize_email(email)
            if email else self._generate_email(first_name, last_name)
        )

        auth_user = self._create_auth_user(
            email=email,
            phone_number=phone_number,
            first_name=first_name,
            last_name=last_name,
            password=password,
            role=role,
        )

        tenant_user = self.model(
            user=auth_user,
            first_name=first_name,
            last_name=last_name,
            phone_number=phone_number,
            email=email,
            role=role,
            **extra_fields,
        )
        tenant_user.save(using=self._db)
        self._assign_permissions(tenant_user)
        return tenant_user

    @transaction.atomic
    def _create_member_user(self, *, first_name, last_name, phone_number,
                            email=None, raw_pin=None, **extra_fields):
        # ✅ No email generation for members — phone is their identity.
        # Generating fake emails causes collisions on re-registration with same name.
        # Still normalize if one was provided, for the same reason as staff users.
        if email:
            email = get_user_model().objects.normalize_email(email)

        auth_user = self._create_auth_user(
            email=email,          # None is fine — handled in _create_auth_user
            phone_number=phone_number,
            first_name=first_name,
            last_name=last_name,
            password=None,
            role="member",
        )

        tenant_user = self.model(
            user=auth_user,
            first_name=first_name,
            last_name=last_name,
            phone_number=phone_number,
            email=email,
            role="member",
            **extra_fields,
        )
        tenant_user.save(using=self._db)

        if raw_pin:
            tenant_user.set_pin(raw_pin)
            # set_pin calls save(update_fields=...) internally — no extra save needed

        return tenant_user

    # =====================================================
    # AUTH USER CREATION (tenant schema only)
    # =====================================================
    def _create_auth_user(self, *, email, phone_number, role,
                          first_name=None, last_name=None, password=None):
        from tenant_accounts.models import TenantUser

        User = get_user_model()
        user_category = TenantUser.ROLE_TO_GLOBAL_CATEGORY.get(role, "business_staff")
        schema = self._get_current_schema()

        # Every tenant gets a fully independent identity now — the same
        # phone/email can be reused to create a separate GlobalUser in a
        # different tenant (own password, own email). A conflict only
        # exists within THIS tenant's own scope. Phone takes priority
        # (primary identity key); email is only consulted when phone
        # doesn't resolve anyone, since staff signup is email-first and
        # won't always supply a matching phone.
        existing_user, matched_on, matched_value = None, None, None
        if phone_number:
            existing_user = User.objects.filter(
                tenant_schema=schema, phone_number=phone_number
            ).first()
            if existing_user:
                matched_on, matched_value = "phone number", phone_number
        if not existing_user and email:
            existing_user = User.objects.filter(
                tenant_schema=schema, email=email
            ).first()
            if existing_user:
                matched_on, matched_value = "email", email

        if existing_user:
            raise ValueError(
                f"A user with this {matched_on} ({matched_value}) already has a "
                f"profile in this tenant."
            )

        return User.objects.create_tenant_user(
            email=email,
            phone_number=phone_number,
            user_category=user_category,
            first_name=first_name,
            last_name=last_name,
            password=password,
        )

    # =====================================================
    # PERMISSIONS (all in tenant schema)
    # =====================================================
    def _assign_permissions(self, tenant_user):
        role   = tenant_user.role
        config = ROLE_POLICY.get(role)

        if not config:
            raise ValueError(f"No permissions config for role '{role}'")

        tenant_user.allowed_apps    = config["apps"]
        tenant_user.allowed_actions = config["actions"]
        tenant_user.save(update_fields=["allowed_apps", "allowed_actions"])

        auth_user            = tenant_user.user
        auth_user.is_staff      = config.get("is_staff", False)
        auth_user.is_superuser  = config.get("is_superuser", False)
        auth_user.save(update_fields=["is_staff", "is_superuser"])

        perms = []
        for app_label in tenant_user.allowed_apps:
            try:
                app = apps.get_app_config(app_label)
                for model in app.get_models():
                    for action in tenant_user.allowed_actions:
                        perms.append(f"{action}_{model._meta.model_name}")
            except LookupError:
                logger.warning(f"App {app_label} not found")

        custom_perms = config.get("custom_perms", [])
        perms.extend([p.split(".")[1] for p in custom_perms])

        perm_objs = Permission.objects.filter(codename__in=perms)
        auth_user.user_permissions.set(perm_objs)

        logger.info(
            f"Permissions assigned for {tenant_user.staff_id} | "
            f"role={role} | permissions={len(perms)}"
        )

    # =====================================================
    # HELPERS
    # =====================================================
    def _get_current_schema(self):
        return connection.schema_name

    def _generate_email(self, first_name, last_name):
        schema = self._get_current_schema()
        return f"{first_name}.{last_name}@{schema}.com".lower()