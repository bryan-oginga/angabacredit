# ─── Patch for AddMemberSerializer ───────────────────────────────────────────
# Replace / extend the existing AddMemberSerializer with these changes.
# Key additions:
#   1. `guarantors` field — accepts a JSON string (from FormData) or a list
#   2. create() — unpacks and creates MemberGuarantor rows after member is saved
#   3. to_representation() — includes guarantors in the response
#
# Add this import at the top of add_member_serializer.py:
#   from members.models.member_guarantor import MemberGuarantor
#   from members.api.serializers.guarantor_serializer import GuarantorInlineSerializer

import json
import logging
from rest_framework import serializers
from django.db import transaction

from members.models import Member
from members.models.member_gaurantor import MemberGuarantor
from tenant_accounts.models import TenantUser
from members.models.member_access_channel import MemberAccessChannel
from members.models.member_next_of_kin import MemberNextOfKin
from members.models.employment_information import EmploymentInfo
from members.api.serializers.gaurantor_serializer import GuarantorInlineSerializer
from branch.models import Branch
from branch.utils import get_or_create_main_branch
from settings.models.tenant_features import TenantFeatures

logger = logging.getLogger(__name__)

FINANCIAL_FIELDS = ("is_kyc_verified", "credit_score", "loan_limit", "registration_fee_paid", "rollover_eligible")


class AccessChannelSerializer(serializers.ModelSerializer):
    class Meta:
        model  = MemberAccessChannel
        fields = ["channel", "is_enabled"]


class NextOfKinSerializer(serializers.Serializer):
    full_name    = serializers.CharField(max_length=150)
    relationship = serializers.CharField(max_length=50)
    phone_number = serializers.CharField(max_length=20)
    alt_phone    = serializers.CharField(max_length=20, required=False, allow_blank=True)
    address      = serializers.CharField(max_length=255, required=False, allow_blank=True)
    photo        = serializers.ImageField(required=False, allow_null=True)
    is_primary   = serializers.BooleanField(required=False, default=False)
    # Picked from existing clients: their profile photo is copied (members.services.kin_photo).
    photo_from_member = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        from members.services.kin_photo import apply_client_photo
        return apply_client_photo(attrs)


class EmploymentInfoSerializer(serializers.Serializer):
    employment_type = serializers.ChoiceField(
        choices=["employed", "self_employed", "farmer", "unemployed"]
    )
    employer_name  = serializers.CharField(max_length=150, required=False, allow_blank=True)
    monthly_income = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True
    )


class AddMemberSerializer(serializers.Serializer):

    # ── TenantUser fields ──────────────────────────────────────────────
    first_name   = serializers.CharField(max_length=150, write_only=True)
    middle_name  = serializers.CharField(max_length=150, required=False, allow_blank=True, write_only=True)
    last_name    = serializers.CharField(max_length=150, write_only=True)
    phone_number = serializers.CharField(max_length=15, write_only=True)
    email        = serializers.EmailField(required=False, allow_blank=True, allow_null=True, write_only=True)

    # ── Member core fields ─────────────────────────────────────────────
    id_number             = serializers.CharField(max_length=20, required=False, allow_blank=True, write_only=True)
    is_kyc_verified       = serializers.BooleanField(required=False, default=False, write_only=True)
    credit_score          = serializers.IntegerField(required=False, min_value=0, max_value=100, write_only=True)
    loan_limit            = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, write_only=True)
    registration_fee_paid = serializers.BooleanField(required=False, default=False, write_only=True)
    rollover_eligible     = serializers.BooleanField(required=False, default=False, write_only=True)
    # Registration fee (members.services.registration_fee): "upfront" / "loan",
    # and — when it's paid now — how, so the payment is recorded as income.
    registration_fee_mode    = serializers.CharField(required=False, allow_blank=True, write_only=True)
    registration_fee_method  = serializers.CharField(required=False, allow_blank=True, write_only=True)
    registration_fee_receipt = serializers.CharField(required=False, allow_blank=True, max_length=100, write_only=True)

    # ── Who brought them in (commissions) ──────────────────────────────
    # Staff default to whoever is registering, except a business admin;
    # a field agent is always credited with their own registrations.
    referred_by       = serializers.PrimaryKeyRelatedField(
        queryset=Member.objects.all(), required=False, allow_null=True, write_only=True)
    referred_by_staff = serializers.PrimaryKeyRelatedField(
        queryset=TenantUser.objects.exclude(role__in=("member", "investor")),
        required=False, allow_null=True, write_only=True)

    # ── Location ───────────────────────────────────────────────────────
    city     = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    town     = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    landmark = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    address  = serializers.CharField(max_length=255, required=False, allow_blank=True, write_only=True)
    county   = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    district   = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    sub_county = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    parish     = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    village    = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    home_latitude      = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True, write_only=True)
    home_longitude     = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True, write_only=True)
    business_latitude  = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True, write_only=True)
    business_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True, write_only=True)

    # ── Personal / business ────────────────────────────────────────────
    date_of_birth  = serializers.DateField(required=False, allow_null=True, write_only=True)
    gender         = serializers.ChoiceField(choices=Member.Gender.choices, required=False, allow_blank=True, write_only=True)
    business_name  = serializers.CharField(max_length=200, required=False, allow_blank=True, write_only=True)
    kra_pin_number = serializers.CharField(max_length=20, required=False, allow_blank=True, write_only=True)
    account_type   = serializers.CharField(max_length=60, required=False, allow_blank=True, write_only=True)
    alt_phone      = serializers.CharField(max_length=20, required=False, allow_blank=True, write_only=True)

    # ── Branch ────────────────────────────────────────────────────────
    # Optional — if omitted (the common case) and multi_branch is enabled,
    # the member lands in the default "Main Branch", reassignable later via
    # PATCH /members/<id>/branch/. Ignored entirely on plans without
    # multi_branch (there's nothing to assign).
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(), required=False, allow_null=True, write_only=True
    )

    # ── Nested ────────────────────────────────────────────────────────
    access_channels = AccessChannelSerializer(many=True, required=False, write_only=True)
    employment      = EmploymentInfoSerializer(required=False, write_only=True)
    next_of_kin     = NextOfKinSerializer(many=True, required=False, write_only=True)

    # ── Guarantors — JSON string from FormData OR a real list ─────────
    # The frontend sends: formData.append("guarantors", JSON.stringify([...]))
    guarantors = serializers.JSONField(required=False, write_only=True)

    # ── Files ─────────────────────────────────────────────────────────
    identification_document = serializers.FileField(required=False, allow_null=True, write_only=True)
    financial_statement     = serializers.FileField(required=False, allow_null=True, write_only=True)
    profile_picture         = serializers.ImageField(required=False, allow_null=True, write_only=True)
    business_licence        = serializers.FileField(required=False, allow_null=True, write_only=True)
    kra_pin                 = serializers.FileField(required=False, allow_null=True, write_only=True)
    business_other          = serializers.FileField(required=False, allow_null=True, write_only=True)
    id_document_front       = serializers.FileField(required=False, allow_null=True, write_only=True)
    id_document_back        = serializers.FileField(required=False, allow_null=True, write_only=True)
    house_photo             = serializers.ImageField(required=False, allow_null=True, write_only=True)

    # ── Read-only output ───────────────────────────────────────────────
    id                = serializers.IntegerField(read_only=True)
    membership_number = serializers.CharField(read_only=True)
    full_name         = serializers.CharField(read_only=True)
    member_phone      = serializers.CharField(source="phone_number", read_only=True)
    member_email      = serializers.CharField(source="email", read_only=True)
    is_activated      = serializers.BooleanField(read_only=True)
    created_at        = serializers.DateTimeField(read_only=True)

    # ── Validation ────────────────────────────────────────────────────

    def validate_phone_number(self, value):
        from members.utils.normalize_phone import normalize_phone
        normalized = normalize_phone(value)
        if normalized.startswith("Invalid"):
            raise serializers.ValidationError(
                "Invalid phone number format. Please use +2567XXXXXXXX or 07XXXXXXXX."
            )
        if TenantUser.objects.filter(phone_number=normalized).exists():
            raise serializers.ValidationError(
                "A member with this phone number already exists in this organisation."
            )
        return normalized

    def validate_account_type(self, value):
        from members.services.required_fields import match_account_type
        value = (value or "").strip()
        if not value:
            return ""
        match = match_account_type(value)
        if match is None:
            raise serializers.ValidationError("Choose one of your organisation's account types.")
        return match

    def validate_alt_phone(self, value):
        if not value or not value.strip():
            return ""
        from members.utils.normalize_phone import normalize_phone
        normalized = normalize_phone(value)
        if normalized.startswith("Invalid"):
            raise serializers.ValidationError("Enter a valid second phone number.")
        return normalized

    def validate_email(self, value):
        if not value:
            return value
        value = value.strip().lower()   # stored lowercase, so the login always matches
        if TenantUser.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A member with this email already exists in this organisation."
            )
        return value

    def validate(self, attrs):
        """
        The organisation's required client details. Staff on the web fill them in
        now; field agents register from the app (no photos or location there),
        so their clients are checked before activation instead.
        """
        from lendpoint.common.geo import valid
        from members.services.required_fields import missing
        for prefix in ("home", "business"):
            lat, lng = attrs.get(f"{prefix}_latitude"), attrs.get(f"{prefix}_longitude")
            if (lat is None) != (lng is None) or (lat is not None and not valid(lat, lng)):
                raise serializers.ValidationError({f"{prefix}_latitude": "That isn't a valid map location."})
        request = self.context.get("request")
        creator = getattr(request, "tenant_user", None) if request is not None else None
        if creator is not None and creator.role != "agent":
            gaps = missing(attrs)
            if gaps:
                raise serializers.ValidationError(
                    {"required_details": [f"Your organisation requires: {', '.join(gaps)}."]})
        return attrs

    def validate_next_of_kin(self, value):
        # The registration form only: imports and the partner API may know one name.
        if self.context.get("full_kin_names") and any(len(k["full_name"].split()) < 2 for k in value):
            raise serializers.ValidationError("Enter the next of kin's first and last name.")
        primary_count = sum(1 for nok in value if nok.get("is_primary", False))
        if len(value) > 0 and primary_count == 0:
            value[0]["is_primary"] = True
        if primary_count > 1:
            raise serializers.ValidationError("Only one next of kin can be marked as primary.")
        return value

    def validate_guarantors(self, value):
        """Accept either a JSON string (FormData) or an already-parsed list."""
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                raise serializers.ValidationError("guarantors must be a valid JSON array.")
        if not isinstance(value, list):
            raise serializers.ValidationError("guarantors must be a list.")

        # Validate each entry with GuarantorInlineSerializer (scalar fields only)
        errors = []
        for i, item in enumerate(value):
            s = GuarantorInlineSerializer(data=item)
            if not s.is_valid():
                errors.append({f"guarantor[{i}]": s.errors})
        if errors:
            raise serializers.ValidationError(errors)

        # The organisation's "no loan of their own" rule (loans.services.guarantor_rules).
        # The client is new, so any match is someone else.
        from loans.services.guarantor_rules import open_loan_block
        for i, item in enumerate(value):
            blocked = open_loan_block({"id_number": item.get("id_number"), "phone_number": item.get("phone_number")})
            if blocked:
                raise serializers.ValidationError(blocked)

        # Auto-assign primary to first if none set
        if value and not any(g.get("is_primary") for g in value):
            value[0]["is_primary"] = True

        return value

    # ── Creation ──────────────────────────────────────────────────────

    @transaction.atomic
    def create(self, validated_data):
        access_channels_data = validated_data.pop("access_channels", [])
        employment_data      = validated_data.pop("employment", None)
        next_of_kin_data     = validated_data.pop("next_of_kin", [])
        guarantors_data      = validated_data.pop("guarantors", [])

        fee_mode    = validated_data.pop("registration_fee_mode", "") or ""
        fee_method  = validated_data.pop("registration_fee_method", "") or "CASH"
        fee_receipt = validated_data.pop("registration_fee_receipt", "") or ""
        first_name   = validated_data.pop("first_name")
        middle_name  = validated_data.pop("middle_name", "")
        last_name    = validated_data.pop("last_name")
        phone_number = validated_data.pop("phone_number")
        email        = validated_data.pop("email", None) or None
        branch       = validated_data.pop("branch", None)

        request = self.context.get("request")
        creator = getattr(request, "tenant_user", None) if request is not None else None
        is_agent = creator is not None and creator.role == "agent"

        # Credit score, loan limit, KYC/fee flags and rollover are judgement
        # calls — only staff who may edit client details can set them at
        # registration. Field agents (and anyone else without members.change)
        # register the person; approvers fill these in.
        if creator is not None and not creator.has_module_perm("members", "change"):
            for key in FINANCIAL_FIELDS:
                validated_data.pop(key, None)

        if TenantFeatures.for_tenant().is_enabled("multi_branch"):
            # Branch-scoped staff register into their own branch — an agent
            # always, others unless they picked one — so the new client is
            # inside the scope they can see.
            from lendpoint.common.scoping import BRANCH_SCOPED_ROLES
            scoped = creator is not None and creator.role in BRANCH_SCOPED_ROLES and creator.branch_id
            if scoped and (is_agent or branch is None):
                branch = creator.branch
            if branch is None:
                # The branch the admin is viewing (navbar switcher), else Main.
                from lendpoint.common.scoping import active_branch_id
                request = self.context.get("request")
                viewing = active_branch_id(request) if request is not None else None
                branch = (Branch.objects.filter(pk=viewing, is_active=True).first() if viewing else None) or get_or_create_main_branch()
        else:
            branch = None  # nothing to assign on plans without multi_branch

        # ── 1. Create TenantUser + auth User ──────────────────────────
        try:
            tenant_user = TenantUser.objects.create_member(
                first_name=first_name,
                middle_name=middle_name,
                last_name=last_name,
                phone_number=phone_number,
                email=email,
                branch=branch,
            )
        except ValueError as e:
            raise serializers.ValidationError({"detail": str(e)})

        # ── 2. Create Member ──────────────────────────────────────────
        profile_picture   = validated_data.pop("profile_picture", None)
        member_field_keys = [
            "id_number", "is_kyc_verified", "credit_score", "loan_limit",
            "registration_fee_paid", "rollover_eligible",
            "city", "town", "landmark", "address", "county", "district", "sub_county", "parish", "village",
            "home_latitude", "home_longitude", "business_latitude", "business_longitude",
            "date_of_birth", "gender", "business_name", "kra_pin_number", "alt_phone", "account_type",
            "identification_document", "financial_statement",
            "business_licence", "kra_pin", "business_other",
            "id_document_front", "id_document_back", "house_photo",
        ]
        member_fields = {k: validated_data[k] for k in member_field_keys
                         if k in validated_data and validated_data[k] is not None}
        referred_by = validated_data.pop("referred_by", None)
        if "referred_by_staff" in validated_data and not is_agent:
            referred_by_staff = validated_data.pop("referred_by_staff")
        else:
            validated_data.pop("referred_by_staff", None)
            referred_by_staff = creator if creator is not None and creator.role not in (
                "business_admin", "member", "investor") else None
        member = Member.objects.create(
            tenant_user=tenant_user,
            registered_by=creator,
            referred_by=referred_by,
            referred_by_staff=referred_by_staff,
            registration_source=(Member.RegistrationSource.AGENT if is_agent
                                 else Member.RegistrationSource.STAFF),
            **member_fields,
        )

        # Save profile_picture on TenantUser, not Member
        if profile_picture is not None:
            tenant_user.profile_picture = profile_picture
            tenant_user.save(update_fields=["profile_picture"])

        # ── 3. Access channels ────────────────────────────────────────
        # The form's choices win over the mobile-on default set by the Member signal.
        for ch in access_channels_data:
            MemberAccessChannel.objects.update_or_create(
                member=member, channel=ch["channel"], defaults={"is_enabled": ch.get("is_enabled", False)},
            )

        # ── 4. Employment ─────────────────────────────────────────────
        if employment_data:
            EmploymentInfo.objects.create(member=member, **employment_data)

        # ── 5. Next of kin ────────────────────────────────────────────
        for nok in next_of_kin_data:
            MemberNextOfKin.objects.create(member=member, **nok)

        # ── 6. Guarantors ─────────────────────────────────────────────
        # NOTE: guarantors_data contains only scalar fields validated above.
        # File uploads for guarantors are handled separately via the
        # /members/{id}/guarantors/ endpoint after creation, because
        # multipart FormData can't nest files inside a JSON array.
        # If you send guarantor files as top-level fields (guarantor_0_id_document etc.)
        # you can wire that up here — see the comment block below.
        for g_data in guarantors_data:
            MemberGuarantor.objects.create(member=member, **g_data)

        # ── 7. Registration fee ───────────────────────────────────────
        self._registration_fee(member, fee_mode, fee_method, fee_receipt, creator)

        logger.info(
            f"[AddMember] Created member {member.membership_number} "
            f"— {member.full_name} ({phone_number})"
        )
        return member

    @staticmethod
    def _registration_fee(member, mode, method, receipt, creator):
        """Paid now → recorded as income (not just ticked); or taken through the first loan."""
        from django.core.exceptions import ValidationError as DjangoValidationError
        from members.services import registration_fee as reg
        if reg.amount_due() is None:
            return
        try:
            mode = reg.validate_mode(mode)
            if member.registration_fee_paid and mode != "loan":
                if creator is not None and not creator.has_module_perm("members", "registration_fee"):
                    raise DjangoValidationError("You can't receive registration fees — leave it unpaid "
                                                "for the person who receives them.")
                member.registration_fee_paid = False   # set again once the money is recorded
                member.registration_fee_mode = "upfront"
                member.save(update_fields=["registration_fee_paid", "registration_fee_mode"])
                reg.record_payment(member, method=method, receipt=receipt,
                                   recorded_by=getattr(creator, "full_name", "") or "")
            elif mode:
                member.registration_fee_mode = mode
                member.registration_fee_paid = False if mode == "loan" else member.registration_fee_paid
                member.save(update_fields=["registration_fee_mode", "registration_fee_paid"])
        except DjangoValidationError as e:
            raise serializers.ValidationError({"registration_fee": e.messages})

    # ── Response ──────────────────────────────────────────────────────

    def to_representation(self, instance):
        rep = {
            "id":                instance.id,
            "membership_number": instance.membership_number,
            "full_name":         instance.full_name,
            "member_phone":      instance.phone_number,
            "member_email":      instance.email or "",
            "is_activated":          instance.is_activated,
            "is_kyc_verified":       instance.is_kyc_verified,
            "registration_fee_paid": instance.registration_fee_paid,
            "rollover_eligible":     instance.rollover_eligible,
            "credit_score":          instance.credit_score,
            "loan_limit":            str(instance.loan_limit),
            "city":                  instance.city,
            "town":                  instance.town,
            "landmark":              instance.landmark,
            "branch_id":             instance.branch_id,
            "branch_name":           instance.branch.name if instance.branch else None,
            "created_at":            instance.created_at.isoformat() if instance.created_at else None,
        }

        if hasattr(instance, "employment"):
            emp = instance.employment
            rep["employment"] = {
                "employment_type": emp.employment_type,
                "employer_name":   emp.employer_name,
                "monthly_income":  str(emp.monthly_income) if emp.monthly_income else None,
            }

        rep["next_of_kin"] = [
            {
                "full_name":    n.full_name,
                "relationship": n.relationship,
                "phone_number": n.phone_number,
                "is_primary":   n.is_primary,
            }
            for n in instance.next_of_kin.all()
        ]

        rep["guarantors"] = [
            {
                "id":           g.id,
                "full_name":    g.full_name,
                "phone_number": g.phone_number,
                "relationship": g.relationship,
                "id_number":    g.id_number,
                "address":      g.address,
                "is_primary":   g.is_primary,
            }
            for g in instance.guarantors.all()
        ]

        return rep