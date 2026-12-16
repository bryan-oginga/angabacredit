import datetime
from django.db import models, transaction, connection
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
import hashlib
import hmac
import os
import uuid
import logging
from tenant_accounts.managers.tenant_user import TenantUserManager
from lendpoint.storage_paths import tenant_prefixed_path

logger = logging.getLogger(__name__)


def tenant_staff_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "staff", unique_name)


def default_shift_days():
    """Monday to Saturday."""
    return [0, 1, 2, 3, 4, 5]


class TenantUser(models.Model):

    ROLE_CHOICES = [
        ("business_admin", "Business Admin"),
        ("credit_admin",   "Credit Admin"),
        ("branch_manager", "Branch Manager"),
        ("loan_officer",   "Loan Officer"),
        ("agent",          "Field Agent"),
        ("auditor",        "Auditor"),
        ("investor",       "Investor"),
        ("member",         "Client"),
    ]

    ROLE_TO_GLOBAL_CATEGORY = {
        "business_admin": "business_admin",
        "credit_admin":   "business_staff",
        "branch_manager": "business_staff",
        "loan_officer":   "business_staff",
        "agent":          "business_staff",
        "auditor":        "business_staff",
        "member":         "business_member",
        "investor":       "business_investor",
    }

    # ── Auth link (same tenant schema) ────────────────────────────────
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tenant_profile",
    )

    # ── Role & identity ───────────────────────────────────────────────
    role       = models.CharField(max_length=30, choices=ROLE_CHOICES)
    staff_id   = models.CharField(max_length=50, unique=True, editable=False)

    # ── Branch scoping ─────────────────────────────────────────────────
    # For staff (branch_manager/loan_officer): the branch they're scoped
    # to everywhere (members, loans, reports). Null for business_admin,
    # who sees all branches.
    # For members: the branch that serves them (set at registration) —
    # Member proxies to this same field rather than duplicating it.
    branch = models.ForeignKey(
        "branch.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff",
    )

    # ── Personal details ──────────────────────────────────────────────
    first_name   = models.CharField(max_length=150)
    middle_name  = models.CharField(max_length=150, blank=True)
    last_name    = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=15, db_index=True)
    email        = models.EmailField(blank=True, null=True)

    # ── Permissions ───────────────────────────────────────────────────
    allowed_apps    = ArrayField(models.CharField(max_length=100), default=list, blank=True)
    allowed_actions = ArrayField(models.CharField(max_length=100), default=list, blank=True)
    # {module: [actions]} — what every API permission check reads. See
    # PERMISSION_CATALOG in tenant_accounts/policy/role_policy.py. The two
    # lists above are the legacy role-level grants, kept only for the Django
    # auth permissions they're synced to.
    permissions = models.JSONField(default=dict, blank=True)
    # business_admin only: rights taken away from this admin, as
    # "module.action" keys from ADMIN_RIGHTS in role_policy (e.g.
    # "loans.disburse", "admins.manage"). Empty = full access, which is what
    # every existing admin has.
    admin_restrictions = ArrayField(models.CharField(max_length=64), default=list, blank=True)

    # ── Status ────────────────────────────────────────────────────────
    is_active         = models.BooleanField(default=True)
    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    # Staff only: may this person sign in (web, app)? Off locks them out
    # without suspending them: the account stays active, so they keep their
    # loans, payroll and commissions. Checked at every login and on every
    # API call (accounts.authentication.tenant_jwt), so it takes effect at once.
    login_enabled     = models.BooleanField(default=True)

    # Working hours: when a staff member (not a business admin) may be signed
    # in, in the workspace's local time. Outside them they can't sign in, and
    # a session that runs past the end stops. Set per staff member by an admin;
    # shift_enabled off = any time. An end before the start runs past midnight.
    # Days: 0 = Monday … 6 = Sunday.
    shift_enabled = models.BooleanField(default=True)
    shift_start   = models.TimeField(default=datetime.time(8, 0))
    shift_end     = models.TimeField(default=datetime.time(18, 0))
    shift_days    = ArrayField(models.PositiveSmallIntegerField(), default=default_shift_days, blank=True)

    # ── PIN auth ──────────────────────────────────────────────────────
    pin_hash        = models.CharField(max_length=128, blank=True, null=True)
    pin_salt        = models.CharField(max_length=64, blank=True, null=True)
    pin_attempts    = models.PositiveIntegerField(default=0)
    pin_locked_until = models.DateTimeField(null=True, blank=True)
    # Lockouts since the last correct PIN. At PIN_LOCKOUTS_BEFORE_RESET the
    # PIN stops working until the client proves the phone again by SMS code
    # (accounts.services.pin_login_service) — so a 4-digit PIN can't be
    # guessed 3-tries-per-30-minutes forever.
    pin_lockouts    = models.PositiveSmallIntegerField(default=0)

    # ── Web login second factor ─────────────────────────────────────────
    # Self-service — each staff/admin controls this for their own login
    # only, from Profile → Security. Defaults to True so existing accounts
    # keep the second factor they already had before this field existed.
    # See accounts.api.serializers.login.TenantTokenObtainPairSerializer._requires_otp.
    otp_login_enabled = models.BooleanField(
        default=True,
        help_text="Require an email+SMS verification code on web login (in addition to the password).",
    )

    # When phone_number or email last changed (None = unchanged since the
    # account was created). Money-out codes aren't sent to a contact that
    # changed in the last 24 hours — see loans.services.disbursement_otp.
    contact_changed_at = models.DateTimeField(null=True, blank=True)

    # ── Metadata ──────────────────────────────────────────────────────
    profile_picture = models.ImageField(null=True, blank=True, upload_to=tenant_staff_upload_path)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.CharField(max_length=150, null=True, blank=True)

    objects = TenantUserManager()

    LOGIN_DISABLED_MESSAGE = "Sign-in has been switched off for your account. Contact your administrator."

    @property
    def shift_applies(self) -> bool:
        return self.role not in ("member", "business_admin") and self.shift_enabled

    def outside_shift_message(self, now=None):
        """Why this staff member can't be signed in right now (outside their working hours), or None."""
        if not self.shift_applies or not getattr(settings, "STAFF_WORKING_HOURS_ENFORCED", True):
            return None
        from zoneinfo import ZoneInfo

        from django.utils import timezone as dj_timezone

        from settings.utils import get_tenant_timezone_name
        local = dj_timezone.localtime(now or dj_timezone.now(), timezone=ZoneInfo(get_tenant_timezone_name()))
        days = set(self.shift_days or [])
        start, end, t = self.shift_start, self.shift_end, local.time()
        if start <= end:
            on = local.weekday() in days and start <= t < end
        else:   # overnight: the part after midnight belongs to the day it started
            on = ((t >= start and local.weekday() in days)
                  or (t < end and (local.weekday() - 1) % 7 in days))
        if on:
            return None
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        day_text = ", ".join(names[d] for d in sorted(days) if 0 <= d <= 6) or "no days"
        return (f"You're outside your working hours ({day_text}, {start:%H:%M}–{end:%H:%M}). "
                "You can sign in during those hours. Ask your administrator if you need access now.")

    @property
    def login_blocked(self) -> bool:
        """A staff member whose sign-in has been switched off (clients use their channel switches)."""
        return self.role != "member" and not self.login_enabled

    def sign_in_block_message(self):
        """Why this staff member may not be signed in right now (sign-in off, outside working hours), or None."""
        if self.login_blocked:
            return self.LOGIN_DISABLED_MESSAGE
        return self.outside_shift_message()

    class Meta:
        db_table = "tenant_users"
        indexes = [
            models.Index(fields=["phone_number"], name="tenant_user_phone_idx"),
            models.Index(fields=["email"],        name="tenant_user_email_idx"),
            models.Index(fields=["role"],         name="tenant_user_role_idx"),
            models.Index(fields=["staff_id"],     name="tenant_user_staff_id_idx"),
        ]

    # ── Helpers ───────────────────────────────────────────────────────

    def _get_tenant_schema(self):
        return connection.schema_name

    def _generate_staff_id(self):
        prefix_map = {
            "business_admin": "BA",
            "credit_admin":   "CA",
            "branch_manager": "BM",
            "loan_officer":   "LO",
            "agent":          "AG",
            "auditor":        "AU",
            "investor":       "IN",
            "member":         "MB",
        }
        prefix = prefix_map.get(self.role, "U")
        return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"

    # ── Save ──────────────────────────────────────────────────────────

    def save(self, *args, **kwargs):
        is_new    = self.pk is None
        old_phone = old_email = None

        if not is_new:
            old = TenantUser.objects.filter(pk=self.pk).first()
            if old:
                old_phone = old.phone_number
                old_email = old.email

        if not self.staff_id:
            self.staff_id = self._generate_staff_id()

        if is_new and not self.permissions:
            from tenant_accounts.policy.role_policy import get_role_permission_defaults
            self.permissions = get_role_permission_defaults(self.role)

        if not is_new and old_phone is not None and (old_phone != self.phone_number or old_email != self.email):
            from django.utils import timezone
            self.contact_changed_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "contact_changed_at"}

        self.full_clean()

        with transaction.atomic():
            # phone_number/email here are denormalized copies of the
            # shared GlobalUser — keep the source of truth in sync so
            # cross-tenant identity reuse (TenantUserManager._create_auth_user)
            # and portal login (email) don't go stale the moment someone
            # edits their contact info from inside one tenant.
            if not is_new and (old_phone != self.phone_number or old_email != self.email):
                self._sync_auth_user()

            super().save(*args, **kwargs)

            if is_new:
                self._create_tenant_index()
            else:
                if old_phone and old_phone != self.phone_number:
                    self._update_phone_in_index(old_phone)

    def _sync_auth_user(self):
        auth_user = self.user
        update_fields = []

        if self.phone_number and self.phone_number != auth_user.phone_number:
            conflict = type(auth_user).objects.filter(
                tenant_schema=self._get_tenant_schema(), phone_number=self.phone_number
            ).exclude(pk=auth_user.pk).exists()
            if conflict:
                raise ValidationError({
                    "phone_number": f"Phone number {self.phone_number} is already "
                                     f"registered to a different account."
                })
            auth_user.phone_number = self.phone_number
            update_fields.append("phone_number")

        if self.email and self.email != auth_user.email:
            conflict = type(auth_user).objects.filter(
                tenant_schema=self._get_tenant_schema(), email=self.email
            ).exclude(pk=auth_user.pk).exists()
            if conflict:
                raise ValidationError({
                    "email": f"Email {self.email} is already registered to a "
                              f"different account."
                })
            auth_user.email = self.email
            update_fields.append("email")

        if update_fields:
            auth_user.save(update_fields=update_fields)

    # ── Index sync (public schema — USSD routing only) ────────────────
    def _create_tenant_index(self):
        from django_tenants.utils import schema_context, get_tenant_model
        from indexing.models import PublicMemberIndex

        tenant_schema = self._get_tenant_schema()

        with schema_context("public"):
            Client = get_tenant_model()
            try:
                client = Client.objects.get(schema_name=tenant_schema)
                # Lookup key MUST include tenant_schema, not phone_number alone —
                # the same phone can have an independent index row in another
                # tenant (cross-tenant membership is allowed by design). A
                # phone-only lookup would silently steal that tenant's USSD
                # routing row instead of creating this tenant's own.
                PublicMemberIndex.objects.update_or_create(
                    phone_number=self.phone_number,
                    tenant_schema=tenant_schema,
                    defaults={
                        "client":    client,
                        "user_role": self.role,
                        "is_active": self.is_active,
                    },
                )
            except Client.DoesNotExist:
                logger.warning(f"Client not found for schema {tenant_schema}")

    # upon phone number change, update the public index to keep it in sync
    def _update_phone_in_index(self, old_phone):
        from django_tenants.utils import schema_context
        from indexing.models import PublicMemberIndex

        with schema_context("public"):
            PublicMemberIndex.objects.filter(
                phone_number=old_phone,
                tenant_schema=self._get_tenant_schema(),
            ).update(phone_number=self.phone_number, updated_at=timezone.now())


    # ── Delete ────────────────────────────────────────────────────────
    def delete(self, *args, **kwargs):
        from django_tenants.utils import schema_context
        from indexing.models import PublicMemberIndex

        phone         = self.phone_number
        tenant_schema = self._get_tenant_schema()
        auth_user     = self.user  # ✅ capture before delete wipes the relation

        # tenant_index is the single source of truth for "does this
        # identity (by phone) still have a membership anywhere else" —
        # every TenantUser row keeps it in sync on save/delete (see
        # _create_tenant_index / _update_phone_in_index). Querying it
        # up front lets us decide deterministically whether the shared
        # GlobalUser is safe to remove, instead of discovering a
        # cross-schema FK conflict reactively at delete time.
        with schema_context("public"):
            PublicMemberIndex.objects.filter(
                phone_number=phone,
                tenant_schema=tenant_schema,
            ).delete()
            still_in_use = PublicMemberIndex.objects.filter(phone_number=phone).exists()

        # Delete TenantUser first (removes the OneToOne constraint)
        super().delete(*args, **kwargs)

        # The GlobalUser can be shared by the same phone number across
        # other tenants (see TenantUserManager._create_auth_user) — leave
        # it in place if tenant_index shows it's still in use elsewhere.
        if auth_user and not still_in_use:
            from django.db import IntegrityError
            try:
                with transaction.atomic():
                    auth_user.delete()
            except IntegrityError:
                # Should only happen if tenant_index has drifted out of
                # sync with the real tenant_users rows — worth
                # investigating if this ever actually fires.
                logger.warning(
                    f"GlobalUser {auth_user.pk} not deleted — still referenced "
                    f"by a tenant_profile elsewhere despite tenant_index showing "
                    f"no remaining entries for phone={phone}. Index may be stale."
                )
    # ── PIN auth ──────────────────────────────────────────────────────

    @property
    def has_pin(self):
        return bool(self.pin_hash and self.pin_salt)

    PIN_MAX_ATTEMPTS = 3
    PIN_LOCK_MINUTES = 30
    PIN_LOCKOUTS_BEFORE_RESET = 2

    def set_pin(self, raw_pin: str):
        salt          = os.urandom(16)
        self.pin_salt = salt.hex()
        self.pin_hash = hashlib.pbkdf2_hmac(
            "sha256", raw_pin.encode(), salt, 100000
        ).hex()
        self.pin_attempts     = 0
        self.pin_locked_until = None
        self.pin_lockouts     = 0
        self.save(update_fields=["pin_hash", "pin_salt", "pin_attempts", "pin_locked_until", "pin_lockouts"])

    @property
    def pin_needs_reset(self):
        """Locked out too often: only a new PIN (after an SMS code) works now."""
        return self.pin_lockouts >= self.PIN_LOCKOUTS_BEFORE_RESET

    def check_pin(self, raw_pin: str) -> bool:
        if self.pin_needs_reset:
            return False
        if self.pin_locked_until and timezone.now() < self.pin_locked_until:
            return False
        if not self.pin_hash or not self.pin_salt:
            return False

        salt     = bytes.fromhex(self.pin_salt)
        expected = hashlib.pbkdf2_hmac("sha256", raw_pin.encode(), salt, 100000).hex()

        if hmac.compare_digest(expected, self.pin_hash):
            self.pin_attempts     = 0
            self.pin_locked_until = None
            self.pin_lockouts     = 0
            success = True
        else:
            self.pin_attempts += 1
            success = False
            if self.pin_attempts >= self.PIN_MAX_ATTEMPTS:
                self.pin_attempts     = 0
                self.pin_locked_until = timezone.now() + timezone.timedelta(minutes=self.PIN_LOCK_MINUTES)
                self.pin_lockouts    += 1

        self.save(update_fields=["pin_attempts", "pin_locked_until", "pin_lockouts"])
        return success

    def is_pin_locked(self):
        return self.pin_needs_reset or bool(self.pin_locked_until and timezone.now() < self.pin_locked_until)

    # ── Validation & properties ───────────────────────────────────────

    def clean(self):
        if self.role not in dict(self.ROLE_CHOICES):
            raise ValidationError({"role": "Invalid role"})

    @property
    def full_name(self):
        return " ".join(filter(None, [self.first_name, self.middle_name, self.last_name]))

    def has_module_perm(self, module, action):
        if self.role == "business_admin":
            # Full access except the admin rights taken away from this admin.
            restrictions = self.admin_restrictions or []
            from tenant_accounts.policy.role_policy import MODULE_WIDE_RESTRICTIONS
            if any(MODULE_WIDE_RESTRICTIONS.get(r) == module for r in restrictions):
                return False
            return f"{module}.{action}" not in restrictions
        return action in (self.permissions or {}).get(module, [])

    @property
    def can_manage_admins(self):
        """May add, edit, suspend or remove other business admins."""
        return self.role == "business_admin" and self.has_module_perm("admins", "manage")

    def effective_permissions(self):
        """{module: [actions]} as the frontend should see them: business_admin gets
        everything except their admin_restrictions, plus admins.manage."""
        if self.role == "business_admin":
            from tenant_accounts.policy.role_policy import MODULE_ACTIONS
            perms = {k: [a for a in v if self.has_module_perm(k, a)] for k, v in MODULE_ACTIONS.items()}
            if self.can_manage_admins:
                perms["admins"] = ["manage"]
            return perms
        return self.permissions or {}

    @property
    def is_admin_user(self):
        return self.role in ("business_admin", "credit_admin", "branch_manager", "loan_officer")

    @property
    def is_investor_user(self):
        return self.role == "investor"

    @property
    def is_auditor_user(self):
        return self.role == "auditor"

    @property
    def is_member_user(self):
        return self.role == "member"

    def get_role_display(self):
        return dict(self.ROLE_CHOICES).get(self.role, "Unknown")

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"