from django.db import models
from django.db import connection
from django.core.validators import FileExtensionValidator
from django.core.exceptions import ValidationError
import uuid
import os

from lendpoint.storage_paths import tenant_prefixed_path


def tenant_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "members", unique_name)

MEMBERSHIP_NUMBER_SEQ = "members_membership_number_seq"


def membership_prefix():
    return connection.schema_name.upper()[:2]


def format_membership_number(n):
    return f"{membership_prefix()}{n:04d}"


def generate_membership_number():
    """
    {2-letter tenant prefix}{running number}, e.g. "PR0001", "PR0002" —
    organizations want numbers that grow, not random ones. The count is a
    Postgres sequence in the tenant's schema (migration 0017), so two members
    saved at once never get the same number. Numbers already taken (older
    random ones, or a staff-set number) are skipped.
    """
    from django.apps import apps
    Member = apps.get_model("members", "Member")

    for _ in range(1000):
        with connection.cursor() as cur:
            cur.execute("SELECT nextval(%s)", [MEMBERSHIP_NUMBER_SEQ])
            candidate = format_membership_number(cur.fetchone()[0])
        if not Member.objects.filter(membership_number=candidate).exists():
            return candidate
    raise ValidationError("Could not generate a unique membership number — try again.")

CRB_STATUS_CHOICES = [
    ('Negative', 'Negative'),
    ('Positive', 'Positive'),
]


class Member(models.Model):
    """
    Member profile - extends TenantUser with financial data.
    Only created for TenantUser with role='member'.
    Does NOT store personal data - gets it from TenantUser via properties.
    ONLY stores member-specific financial/loan data.
    """

    tenant_user = models.OneToOneField(
        "tenant_accounts.TenantUser",
        on_delete=models.CASCADE,
        related_name="member_profile",
        help_text="Link to TenantUser (must have role='member')"
    )

    # Financial info
    credit_score    = models.PositiveIntegerField(default=0)
    credit_decision = models.CharField(max_length=50, null=True, blank=True)
    account_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        help_text="Current account balance (calculated from ledger)"
    )
    loan_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    CRB_status = models.CharField(
        max_length=100,
        default='Positive',
        null=True,
        blank=True,
        choices=CRB_STATUS_CHOICES,
    )
    id_number = models.CharField(max_length=20, null=True, blank=True)

    # Membership metadata
    membership_number = models.CharField(
        max_length=20,
        blank=True,
        unique=True,
        db_index=True,
        help_text="Unique auto-generated membership number"
    )
    is_activated = models.BooleanField(default=False, help_text="Is the client activated?")
    is_kyc_verified = models.BooleanField(default=False)
    registration_fee_paid = models.BooleanField(default=False)
    # How this client pays the registration fee (members.services.registration_fee):
    # "" / upfront = before activation; loan = taken with their first loan.
    registration_fee_mode = models.CharField(
        max_length=10, blank=True, default="",
        choices=[("", "Not chosen"), ("upfront", "Paid upfront"), ("loan", "Through first loan")],
    )
    # The loan that carries the fee (mode "loan") — it's charged on this one only.
    registration_fee_loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    rollover_eligible = models.BooleanField(default=False)

    overdue_strategy = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        default=None,
        choices=[
            ("penalty", "Apply Penalty Automatically"),
            ("rollover", "Flag for Rollover — No Penalty"),
        ],
        help_text=(
            "Per-member override of the overdue loan strategy. Only consulted "
            "when the organization's governance overdue_strategy is 'per_member'. "
            "Left unset (null), the member's overdue loans are flagged for manual "
            "staff review instead of an automatic action being chosen for them."
        ),
    )
    activated_at = models.DateTimeField(null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)

    # Hard block on new loans (blacklist). The record, loans, payments and notes are untouched;
    # every channel that creates a loan checks it (staff, API, portal, USSD).
    do_not_lend = models.BooleanField(default=False, db_index=True)
    do_not_lend_reason = models.CharField(max_length=300, blank=True, default="")
    do_not_lend_on = models.DateTimeField(null=True, blank=True)
    do_not_lend_by = models.CharField(max_length=255, blank=True, default="")

    # Client asked not to get promotional SMS (Data Protection Act). Bulk SMS
    # marked "promotional" skips them; loan reminders and notices still go.
    sms_promotions_opt_out = models.BooleanField(default=False)

    # The staff member who looks after this client. With governance
    # officers_see_own_clients_only on, a loan officer sees only their own
    # clients (lendpoint.common.scoping.scope_members).
    account_manager = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="managed_members",
    )

    # Where the client stood in the system they were migrated from (e.g.
    # Loandisk): with a running loan, defaulted, or closed. Blank for clients
    # who never came from another system.
    class LegacyPosition(models.TextChoices):
        RUNNING   = "running",   "Running loan"
        DEFAULTED = "defaulted", "Defaulted"
        CLOSED    = "closed",    "Closed"

    legacy_position = models.CharField(max_length=12, choices=LegacyPosition.choices, blank=True, default="",
                                       db_index=True)

    # How this member first entered the system. WEB_SELF rows are leads from
    # the public /register page — staff call them and complete the rest of
    # the profile before activating.
    class RegistrationSource(models.TextChoices):
        STAFF       = "STAFF", "Staff (registration form)"
        BULK_IMPORT = "BULK_IMPORT", "Bulk upload"
        WEB_SELF    = "WEB_SELF", "Web self-registration"
        MOBILE_SELF = "MOBILE_SELF", "Mobile self-registration"
        USSD_SELF   = "USSD_SELF", "USSD self-registration"
        AGENT       = "AGENT", "Field agent"

    registration_source = models.CharField(
        max_length=20,
        choices=RegistrationSource.choices,
        default=RegistrationSource.STAFF,
        db_index=True,
    )
    # What a self-registering applicant typed into "Who referred you?" —
    # free text, kept so staff can follow up with the referrer.
    referrer_details = models.CharField(max_length=255, blank=True, default="")
    # The staff member who registered this client (any role). A field agent
    # sees only the clients they registered — see scoping.agent_lookup.
    registered_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="registered_members",
    )
    # Who gets the commission for bringing this client in (see the commissions
    # app): an existing client who referred them, and the staff member who
    # brought them in. Separate from registered_by — whoever typed the client
    # in isn't always who found them.
    referred_by = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="referrals",
    )
    referred_by_staff = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="clients_brought",
    )

    business_licence   = models.FileField(null=True, blank=True, upload_to=tenant_upload_path, validators=[FileExtensionValidator(["pdf","jpg","jpeg","png"])])
    kra_pin            = models.FileField(null=True, blank=True, upload_to=tenant_upload_path, validators=[FileExtensionValidator(["pdf","jpg","jpeg","png"])])
    business_other     = models.FileField(null=True, blank=True, upload_to=tenant_upload_path, validators=[FileExtensionValidator(["pdf","jpg","jpeg","png"])])

    # Location
    city = models.CharField(max_length=100, null=True, blank=True)
    town = models.CharField(max_length=100, null=True, blank=True)
    landmark = models.CharField(max_length=100, null=True, blank=True)
    address = models.CharField(max_length=255, blank=True, default="")
    county = models.CharField(max_length=100, blank=True, default="")
    # Address levels of countries whose forms ask for them, with `county`
    # (members.services.address_levels): Uganda's district down to village / cell.
    district = models.CharField(max_length=100, blank=True, default="")
    sub_county = models.CharField(max_length=100, blank=True, default="")
    parish = models.CharField(max_length=100, blank=True, default="")
    village = models.CharField(max_length=100, blank=True, default="")
    # Text, not a number: Kenyan postal codes keep their leading zeros (00100).
    postal_code = models.CharField(max_length=20, blank=True, default="")
    # Map pins (WGS84), set from a Google Maps link, a pin dropped on the map or
    # the staff member's current position. Opened in Google Maps for directions.
    home_latitude      = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    home_longitude     = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    business_latitude  = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    business_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    # What happens to this client's loans still unpaid at maturity
    # (loans.services.maturity_service): blank = each product's setting,
    # "none" = nothing automatic. A loan's own setting still wins.
    maturity_action = models.CharField(max_length=20, blank=True, default="")
    # Photo of the client's house / premises, for field verification.
    house_photo = models.ImageField(null=True, blank=True, upload_to=tenant_upload_path)

    # Personal details a migrating lender's records carry (Loandisk exports
    # all of these). Blank for clients registered through the normal forms.
    class Gender(models.TextChoices):
        MALE   = "male", "Male"
        FEMALE = "female", "Female"
        OTHER  = "other", "Other"

    title         = models.CharField(max_length=10, blank=True, default="")
    gender        = models.CharField(max_length=10, choices=Gender.choices, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    business_name = models.CharField(max_length=200, blank=True, default="")
    # One of GovernanceSettings.client_account_types when it was set. A label only: no balance.
    account_type  = models.CharField(max_length=60, blank=True, default="")
    alt_phone     = models.CharField(max_length=20, blank=True, default="")
    # The PIN itself; kra_pin above is the uploaded certificate.
    kra_pin_number = models.CharField(max_length=20, blank=True, default="")
    # Other systems' custom fields with no column here, keyed by their label.
    extra_fields = models.JSONField(default=dict, blank=True)

    # Check-off: who pays this client's salary (and deducts their installments).
    employer       = models.ForeignKey("members.Employer", on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name="employees")
    payroll_number = models.CharField(max_length=50, blank=True, default="")

    # Id in the system this client was migrated from (e.g. Loandisk Borrower Id).
    external_ref = models.CharField(max_length=50, blank=True, default="", db_index=True)

    # Documents
    # identification_document is kept (not dropped) for any pre-existing
    # uploads — the personal-documents form now captures front/back
    # separately instead of this single slot.
    identification_document = models.FileField(
        null=True,
        blank=True,
        upload_to=tenant_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    id_document_front = models.FileField(
        null=True,
        blank=True,
        upload_to=tenant_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    id_document_back = models.FileField(
        null=True,
        blank=True,
        upload_to=tenant_upload_path,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    financial_statement = models.FileField(
        null=True,
        blank=True,
        upload_to=tenant_upload_path,
        validators=[FileExtensionValidator(["pdf"])],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tenant_user__first_name", "tenant_user__last_name"]
        indexes = [
            models.Index(fields=["membership_number"], name="member_number_idx"),
            models.Index(fields=["tenant_user"], name="member_tenant_user_idx"),
        ]
        permissions = [
            ("can_add_member", "Can add new members"),
            ("can_activate_member", "Can activate members"),
            ("can_deactivate_member", "Can deactivate members"),
            ("can_verify_kyc", "Can verify KYC"),
            ("can_view_member_financials", "Can view member financial data"),
            ("can_edit_member_financials", "Can edit member financial data"),
        ]

    def clean(self):
        super().clean()
        if self.tenant_user and self.tenant_user.role != 'member':
            raise ValidationError(
                "TenantUser must have role='member' for Member profile"
            )

    def save(self, *args, **kwargs):
        # Numbered on first save, not as a field default — a default would
        # take a number for every unsaved Member() and leave gaps.
        if not self.membership_number:
            self.membership_number = generate_membership_number()
        super().save(*args, **kwargs)

    # ── Proxy properties ──────────────────────────────────────────────

    @property
    def first_name(self):
        return self.tenant_user.first_name if self.tenant_user else ""

    @property
    def last_name(self):
        return self.tenant_user.last_name if self.tenant_user else ""

    @property
    def full_name(self):
        return self.tenant_user.full_name if self.tenant_user else ""

    @property
    def branch(self):
        return self.tenant_user.branch if self.tenant_user else None

    @property
    def branch_id(self):
        return self.tenant_user.branch_id if self.tenant_user else None

    @property
    def email(self):
        return self.tenant_user.email if self.tenant_user else ""

    @property
    def phone_number(self):
        return self.tenant_user.phone_number if self.tenant_user else ""

    
    # In Member model

    def collateral_photos_by_category(self):
        from itertools import groupby
        photos = self.collateral_photos.all()
        grouped = {}
        for photo in photos:
            grouped.setdefault(photo.get_category_display(), []).append(photo)
        return grouped

    @property
    def is_fully_activated(self):
        return (
            self.is_activated
            and self.tenant_user.is_active
            and self.is_kyc_verified
        )

    def can_use_ussd(self):
        from members.models.member_access_channel import MemberAccessChannel
        ussd_channel = self.access_channels.filter(channel="USSD").first()
        return (
            ussd_channel is not None
            and ussd_channel.is_enabled
            and self.is_activated
            and self.tenant_user.is_active
            and self.tenant_user.has_pin
            and not self.tenant_user.is_pin_locked()
        )

    def can_use_mobile(self):
        channel = self.access_channels.filter(channel="MOBILE").first()
        return channel is not None and channel.is_enabled and self.is_activated

    def can_use_web(self):
        channel = self.access_channels.filter(channel="WEB").first()
        return channel is not None and channel.is_enabled and self.is_activated

    # ── Internal helpers ──────────────────────────────────────────────

    def _get_tenant_schema(self):
        if self.tenant_user:
            return self.tenant_user._get_tenant_schema()
        return None

    # ── PIN delegation ─────────────────────────────────────────────────

    def check_pin(self, pin: str) -> bool:
        return self.tenant_user.check_pin(pin)

    def is_pin_locked(self) -> bool:
        return self.tenant_user.is_pin_locked()

    def set_pin(self, pin: str) -> None:
        self.tenant_user.set_pin(pin)

    # ── Ledger delegation ──────────────────────────────────────────────

    def get_ledger_balance(self):
        from backend.finance.services.general_ledger_service import GeneralLedgerService
        return GeneralLedgerService.get_member_balance(self)

    def get_statement(self, start_date=None, end_date=None):
        from backend.finance.services.general_ledger_service import GeneralLedgerService
        return GeneralLedgerService.get_member_statement(self, start_date, end_date)

    def __str__(self):
        return f"{self.membership_number}: {self.full_name}"