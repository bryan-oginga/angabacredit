from django_tenants.models import TenantMixin
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.core.validators import RegexValidator
import uuid
import logging
import random
import secrets
import string

logger = logging.getLogger(__name__)

class Client(TenantMixin):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending Setup"
        PENDING_VERIFICATION = "pending_verification", "Awaiting Email Verification"
        CREATING = "creating", "Creating Schema"
        PROVISIONING = "provisioning", "Provisioning Data"
        ACTIVE = "active", "Active"
        ERROR = "failed", "Setup Failed"
        SUSPENDED = "suspended", "Suspended"
        ARCHIVED = "archived", "Archived"

    class SuspensionReason(models.TextChoices):
        NON_PAYMENT = "non_payment", "Non-Payment"
        TRIAL_EXPIRED = "trial_expired", "Trial Expired"
        ADMIN_ACTION = "admin_action", "Admin Action"
        POLICY_VIOLATION = "policy_violation", "Policy Violation"

    subdomain = models.CharField(
        max_length=63,
        unique=True,
        validators=[RegexValidator(
            regex=r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?$',
            message="Invalid subdomain format"
        )]
    )
    schema_name = models.CharField(max_length=63, unique=True, blank=True, null=True)
    organization_name = models.CharField(max_length=255)
    organization_email = models.EmailField(null=True, blank=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    phone_number = models.CharField(
        max_length=15,
        unique=True,
        null=True,
        blank=True,
        validators=[RegexValidator(
            regex=r'^\+?1?\d{9,15}$',
            message="Invalid phone format"
        )]
    )
    billing_address = models.TextField(null=True, blank=True)

    account_number = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    organization_code = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)

    # ── Referral program ────────────────────────────────────────────────
    # Every client gets its own code so its staff can refer other
    # organizations to the platform. referred_by is set once, at signup,
    # from the `ref` query param carried through onboarding.
    referral_code = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    referred_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="referrals_made",
    )

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    is_active = models.BooleanField(default=True)
    # Whether this institution's clients and staff may use the LendPoint
    # mobile app. On by default — Google Play classes the app as account
    # servicing ("Other financial features"), so no per-lender licence check
    # is needed. The platform can still switch an institution off. Enforced at
    # mobile sign-in and on every MOBILE-channel token. Toggled from the admin
    # portal (client page → Mobile app), not Django admin.
    mobile_app_enabled = models.BooleanField(
        default=True,
        help_text="Allow this institution's clients and staff to use the LendPoint mobile app.",
    )
    # Secret part of this tenant's M-Pesa callback URLs
    # (/integrations/c2b/confirmation/<schema>/<token>/ etc.), so knowing the
    # organisation's name isn't enough to find them. Set for every new
    # client; blank on older clients, whose URLs (already registered with
    # Safaricom) stay token-less — see integrations.utils.mpesa_helpers.
    mpesa_callback_token = models.CharField(max_length=64, blank=True, default="", editable=False)
    # SMS sent on LendPoint's own SMS account (the client has no gateway of
    # their own) is capped — see clients.services.platform_sms. Blank = the
    # default cap (trial total / paid monthly); a number replaces it.
    platform_sms_limit = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Custom cap on SMS units sent on LendPoint's SMS account. Blank = default.",
    )
    # Who pays for this client's SMS — see clients.services.platform_sms and
    # billing.sms_billing. Set from the admin portal (client page → SMS).
    class SMSBilling(models.TextChoices):
        AUTO = "auto", "Automatic"            # own gateway if they have one, else billed monthly
        MONTHLY = "monthly", "Bill monthly"   # always LendPoint's account, on their invoice
        WALLET = "wallet", "Own wallet"       # only their own gateway (codes may still use ours)

    sms_billing = models.CharField(max_length=10, choices=SMSBilling.choices, default=SMSBilling.AUTO)
    sms_rate = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
                                   help_text="KES per SMS. Blank = the default rate.")
    sms_sender_id = models.CharField(max_length=11, blank=True, default="",
                                     help_text="Sender ID on LendPoint's SMS account. Blank = the shared one.")
    onboarding_completed_at = models.DateTimeField(null=True, blank=True)
    provisioning_started_at = models.DateTimeField(null=True, blank=True)
    last_error_message = models.TextField(blank=True, null=True)

    # ── Suspension audit trail ────────────────────────────────────────
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.CharField(
        max_length=30, choices=SuspensionReason.choices, null=True, blank=True
    )
    suspension_note = models.TextField(null=True, blank=True)
    suspended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="suspended_clients",
    )

    # ── Trial & payment lifecycle ─────────────────────────────────────
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    grace_period_ends_at = models.DateTimeField(null=True, blank=True)

    # ── Activity tracking ───────────────────────────────────────────────
    # Bumped (throttled, at most once per 5 minutes) whenever any user
    # belonging to this tenant makes an authenticated API request — see
    # accounts.authentication.tenant_jwt.TenantJWTAuthentication. This is
    # the only cross-schema-cheap way to answer "is this tenant still
    # logging in", since TenantUser rows live inside each tenant's own
    # Postgres schema and can't be joined from here.
    last_activity_at = models.DateTimeField(null=True, blank=True)
    # Who that last activity was and how they came in — see
    # clients.services.activity_tracker. actor: admin/staff/client/investor;
    # channel: web/mobile/ussd; blocked: the workspace was suspended at the
    # time, so the visit only reached the paywall (or USSD's "unavailable").
    last_activity_actor   = models.CharField(max_length=20, blank=True, default="")
    last_activity_channel = models.CharField(max_length=10, blank=True, default="")
    last_activity_user    = models.CharField(max_length=255, blank=True, default="")
    last_activity_blocked = models.BooleanField(default=False)
    # Latest visit per "actor:channel" pair, so clients dialling USSD don't
    # hide when staff last logged in:
    # {"staff:web": {"at": iso, "user": "...", "blocked": false}, ...}
    activity_breakdown = models.JSONField(default=dict, blank=True)

    # ── Plan ─────────────────────────────────────────────────────────
    plan_slug = models.CharField(
        max_length=20, null=True, blank=True,
        help_text="Chosen plan slug (microfinance/professional/enterprise). "
                  "Drives feature preset. Independent of trial vs paid billing state."
    )
    # Per-client exceptions to the plan's features, set from the admin panel:
    # {"accounting_advanced": {"enabled": true, "until": "2027-01-31", "note": "..."}}.
    # Applied on top of the plan preset (subscriptions.preset_service); an
    # override past its "until" date is dropped by clients.expire_feature_overrides.
    feature_overrides = models.JSONField(default=dict, blank=True)

    # ── Email verification (public self-serve signup path) ────────────
    email_verified = models.BooleanField(default=True)
    email_verification_token = models.CharField(
        max_length=64, null=True, blank=True, unique=True, db_index=True
    )
    email_verification_expires_at = models.DateTimeField(null=True, blank=True)

    # ── Schema deletion pipeline ──────────────────────────────────────
    schema_deletion_scheduled_at = models.DateTimeField(null=True, blank=True)
    schema_deleted_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    auto_create_schema = False

    class Meta:
        verbose_name = "Client"
        verbose_name_plural = "Clients"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["subdomain"], name="client_subdomain_idx"),
            models.Index(fields=["status"], name="client_status_idx"),
            models.Index(fields=["is_active"], name="client_active_idx"),
            models.Index(fields=["trial_ends_at"], name="client_trial_ends_idx"),
            models.Index(fields=["grace_period_ends_at"], name="client_grace_period_idx"),
            models.Index(fields=["schema_deletion_scheduled_at"], name="client_schema_del_idx"),
            models.Index(fields=["last_activity_at"], name="client_last_activity_idx"),
        ]

    def __str__(self):
        return f"{self.organization_name} ({self.subdomain})"

    def save(self, *args, **kwargs):
        if not self.pk:
            if not self.account_number:
                self.account_number = self._generate_account_number()
                logger.info(f"Generated account number {self.account_number} for {self.organization_name}")
            if not self.organization_code:
                self.organization_code = self._generate_organization_code()
            if not self.referral_code:
                self.referral_code = self._generate_referral_code()
            if not self.mpesa_callback_token:
                # Hex only: Safaricom rejects callback URLs containing certain
                # words, and hex can't spell any of them.
                self.mpesa_callback_token = secrets.token_hex(16)
        if not self.schema_name:
            self.schema_name = self._generate_schema_name()
        super().save(*args, **kwargs)

    def _generate_account_number(self):
        while True:
            prefix = 'ACC'
            digits = ''.join(random.choices(string.digits, k=3))
            suffix = random.choice(string.ascii_uppercase)
            num = f"{prefix}{digits}{suffix}"
            if not Client.objects.filter(account_number=num).exists():
                return num

    def _generate_organization_code(self):
        # 6 digits, never starting with 0 (900,000 combinations): clients type
        # this on a phone's number pad when they sign up in the mobile app
        # (accounts.api.views.mobile_account.MemberJoinRequestView), so digits
        # only — no O/0 or B/8 mix-ups, no leading zero for a spreadsheet to
        # drop. Same scheme as ChamaPoint.
        #
        # Guessing a valid code only lets someone sign up as a PENDING client
        # (staff must still approve, and /auth/join/ is rate-limited per IP);
        # it reveals the institution's name, nothing else.
        while True:
            code = str(secrets.randbelow(900_000) + 100_000)
            if not Client.objects.filter(organization_code=code).exists():
                return code

    def _generate_referral_code(self):
        base = "".join(ch for ch in self.organization_name.upper() if ch.isalnum())[:8] or "LOAN"
        while True:
            code = f"{base}{''.join(random.choices(string.digits, k=4))}"
            if not Client.objects.filter(referral_code=code).exists():
                return code

    def _generate_schema_name(self):
        base_name = self.subdomain.lower().replace("-", "_")
        if base_name[0].isdigit():
            base_name = f"t_{base_name}"
        schema_name = base_name
        for counter in range(1, 10):
            if not Client.objects.filter(schema_name=schema_name).exclude(pk=self.pk).exists():
                return schema_name
            schema_name = f"{base_name}_{counter}"
        # Fallback: append short UUID segment to guarantee uniqueness
        schema_name = f"{base_name}_{uuid.uuid4().hex[:6]}"
        return schema_name
    
    @property
    def ussd_code(self):
        if hasattr(self, 'telecom_settings'):
            return self.telecom_settings.get_ussd_code()
        return "*123#"

    @classmethod
    def get_current(cls, schema_name=None):
        if schema_name:
            return cls.objects.get(schema_name=schema_name)
        raise ValueError("schema_name is required when using get_current as a class method.")
    


    
    def mark_provisioning_started(self):
        self.status = self.Status.CREATING
        self.provisioning_started_at = timezone.now()
        self.last_error_message = None
        self.save(update_fields=["status", "provisioning_started_at", "last_error_message"])

    def mark_active(self):
        self.status = self.Status.ACTIVE
        self.onboarding_completed_at = timezone.now()
        self.is_active = True
        self.last_error_message = None
        self.save(update_fields=["status", "onboarding_completed_at", "is_active", "last_error_message"])

    def suspend(self, reason, note="", by=None):
        self.status = self.Status.SUSPENDED
        self.is_active = False
        self.suspended_at = timezone.now()
        self.suspension_reason = reason
        self.suspension_note = note
        self.suspended_by = by
        self.save(update_fields=[
            "status", "is_active", "suspended_at",
            "suspension_reason", "suspension_note", "suspended_by",
        ])
        logger.info(
            f"[Lifecycle] Client {self.account_number} suspended — "
            f"reason={reason} by={getattr(by, 'email', 'system')}"
        )

    def reactivate(self, by=None, until=None):
        """
        Restore a suspended workspace to ACTIVE.

        `until`, when given, is the new deadline the admin selected for this
        reactivation (e.g. now + 7/14/30 days, or a custom date). It is
        written to whichever of trial_ends_at / grace_period_ends_at was
        already set — those are exactly the fields the auto-suspend beat
        tasks (auto_suspend_expired_trials, auto_suspend_non_paying) filter
        on, so without this the very next run would immediately re-suspend
        the client on the stale pre-reactivation timestamp.
        """
        self.status = self.Status.ACTIVE
        self.is_active = True
        self.suspended_at = None
        self.suspension_reason = None
        self.suspension_note = None
        self.suspended_by = None
        update_fields = [
            "status", "is_active", "suspended_at",
            "suspension_reason", "suspension_note", "suspended_by",
        ]
        if until is not None:
            if self.trial_ends_at is not None:
                self.trial_ends_at = until
                update_fields.append("trial_ends_at")
            if self.grace_period_ends_at is not None:
                self.grace_period_ends_at = until
                update_fields.append("grace_period_ends_at")
        self.save(update_fields=update_fields)
        logger.info(
            f"[Lifecycle] Client {self.account_number} reactivated "
            f"by={getattr(by, 'email', 'system')} until={until.isoformat() if until else 'n/a'}"
        )

    def clear_lifecycle_deadlines(self):
        """
        Fully paid up — clear both auto-suspend deadlines so neither beat
        task can match this client again until a new billing cycle sets a
        fresh one. Called on confirmed payment (STK/Paystack/manual).
        """
        update_fields = []
        was_trial = self.trial_ends_at is not None
        if was_trial:
            self.trial_ends_at = None
            update_fields.append("trial_ends_at")
        if self.grace_period_ends_at is not None:
            self.grace_period_ends_at = None
            update_fields.append("grace_period_ends_at")
        if update_fields:
            self.save(update_fields=update_fields)
        if was_trial and self.schema_name and self.plan_slug:
            # A paid trial gets the features kept off during trials
            # (subscriptions.presets.TRIAL_EXCLUDED_FEATURES).
            from subscriptions.preset_service import apply_plan_feature_preset
            try:
                apply_plan_feature_preset(self)
            except Exception:
                logger.exception("[Lifecycle] Re-applying plan features for %s failed", self.schema_name)

    def archive(self, deletion_days=30, by=None):
        """Move to ARCHIVED and schedule schema deletion after deletion_days."""
        self.status = self.Status.ARCHIVED
        self.is_active = False
        self.schema_deletion_scheduled_at = timezone.now() + timezone.timedelta(days=deletion_days)
        self.save(update_fields=["status", "is_active", "schema_deletion_scheduled_at"])
        logger.info(
            f"[Lifecycle] Client {self.account_number} archived — "
            f"schema drop scheduled in {deletion_days}d "
            f"by={getattr(by, 'email', 'system')}"
        )

    @property
    def is_trial_expired(self):
        return bool(self.trial_ends_at and timezone.now() > self.trial_ends_at)

    @property
    def activity_status(self):
        """
        Coarse activity bucket for the Clients list dormancy filter.
        active: someone logged in within the last 7 days.
        idle: last seen 7-30 days ago.
        dormant: last seen 30+ days ago, or never.
        """
        if not self.last_activity_at:
            return "dormant"
        days = (timezone.now() - self.last_activity_at).days
        if days <= 7:
            return "active"
        if days <= 30:
            return "idle"
        return "dormant"

    @property
    def is_in_grace_period(self):
        return bool(
            self.grace_period_ends_at
            and timezone.now() < self.grace_period_ends_at
        )

    def verify_email(self):
        """
        Called when the public signup user clicks the verification link.
        Activates the workspace and clears the token so it can't be reused.
        """
        self.email_verified = True
        self.is_active = True
        self.status = self.Status.ACTIVE
        self.email_verification_token = None
        self.email_verification_expires_at = None
        self.save(update_fields=[
            "email_verified", "is_active", "status",
            "email_verification_token", "email_verification_expires_at",
        ])
        logger.info(f"[Lifecycle] Client {self.account_number} email verified — workspace activated")
