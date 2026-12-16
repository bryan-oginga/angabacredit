from django.conf import settings
import secrets
import string
import logging

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from rest_framework import serializers
from staff.models.staff import Staff
from tenant_accounts.models.tenant_user import TenantUser
from tenant_accounts.policy.role_policy import ROLE_POLICY, get_role_permission_defaults
from staff.api.serializers.permissions_field import AdminRestrictionsField, PermissionsField
from branch.models import Branch
from settings.models.tenant_features import TenantFeatures

BRANCH_SCOPED_ROLES = ("branch_manager", "loan_officer", "agent")

User = get_user_model()
logger = logging.getLogger(__name__)


def _generate_password(length=6):
    """A new staff member's starting password, e.g. "hd7k4m" — see lendpoint.common.easy_password."""
    from lendpoint.common.easy_password import easy_password
    return easy_password(length)


def _send_credentials_sms(phone_number, first_name, password):
    """Send login credentials via SMS. Silently logs on failure — never blocks registration."""
    try:
        from notifications.services.sms_service import SMSService
        message = (
            f"Hi {first_name}, your {settings.PLATFORM_NAME} staff account has been created. "
            f"Password: {password}. Please log in and change your password immediately."
        )
        SMSService().send_raw(phone_number, message, essential=True)
        logger.info("[StaffAdd] Credentials SMS sent to %s", phone_number)
    except Exception as exc:
        logger.warning("[StaffAdd] Could not send credentials SMS to %s: %s", phone_number, exc)


def _send_credentials_email(email, first_name, password, role_display=None):
    """Send login credentials via the styled staff_credentials email. Silently logs on failure."""
    if not email:
        return
    try:
        from notifications.services.dispatcher import NotificationDispatcher
        from notifications.services.sms_signature import get_brand_signature
        from settings.models.organization_profile import OrganizationProfile
        from staff.utils.tenant_login_url import build_tenant_login_url

        profile = OrganizationProfile.objects.filter(id=1).first()
        organization_name = (profile.trading_name or profile.organization_name) if profile else settings.PLATFORM_NAME

        NotificationDispatcher().trigger(
            event="staff_credentials",
            recipient=email,
            context={
                "first_name": first_name,
                "email": email,
                "password": password,
                "login_url": build_tenant_login_url(),
                "organization_name": organization_name,
                "role_display": role_display,
                "is_reset": False,
                "brand_signature": get_brand_signature(),
            },
            send_sms=False,
        )
        logger.info("[StaffAdd] Credentials email sent to %s", email)
    except Exception as exc:
        logger.warning("[StaffAdd] Could not send credentials email to %s: %s", email, exc)


class StaffAddSerializer(serializers.ModelSerializer):

    first_name = serializers.CharField(write_only=True)
    middle_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    last_name = serializers.CharField(write_only=True)
    phone_number = serializers.CharField(write_only=True)
    email = serializers.EmailField(write_only=True, required=False, allow_blank=True)

    # Staff roles only — a "member" TenantUser can't have a Staff profile
    # (Staff.clean), which used to surface as a 500 instead of a 400.
    role = serializers.ChoiceField(
        choices=[(v, l) for v, l in TenantUser.ROLE_CHOICES if v != "member"],
        write_only=True
    )
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(), write_only=True, required=False, allow_null=True
    )

    job_title = serializers.CharField()
    department = serializers.CharField(required=False, allow_blank=True)
    # The form shows the staff number before saving, so it sends the one it
    # displayed; omitted → Staff's own generate_employee_id default.
    employee_id = serializers.RegexField(
        r"^EMP-[0-9A-F]{6}$", required=False,
        error_messages={"invalid": "Staff number must look like EMP-1A2B3C."},
    )
    id_number = serializers.CharField(required=False, allow_blank=True, max_length=30)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    town = serializers.CharField(required=False, allow_blank=True, max_length=100)
    landmark = serializers.CharField(required=False, allow_blank=True, max_length=150)
    district = serializers.CharField(required=False, allow_blank=True, max_length=100)
    county = serializers.CharField(required=False, allow_blank=True, max_length=100)
    sub_county = serializers.CharField(required=False, allow_blank=True, max_length=100)
    parish = serializers.CharField(required=False, allow_blank=True, max_length=100)
    village = serializers.CharField(required=False, allow_blank=True, max_length=100)
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    id_document_front = serializers.FileField(required=False, allow_null=True)
    id_document_back = serializers.FileField(required=False, allow_null=True)
    is_suspended = serializers.BooleanField(default=False)

    # Optional per-staff-member {module: [actions]} — falls back to the
    # role's defaults (ROLE_PERMISSION_DEFAULTS) in create() if omitted.
    permissions = PermissionsField(write_only=True, required=False)
    # business_admin only: rights this new admin starts without (ADMIN_RIGHTS).
    admin_restrictions = AdminRestrictionsField(write_only=True, required=False)

    def validate_employee_id(self, value):
        if Staff.objects.filter(employee_id=value).exists():
            raise serializers.ValidationError("This staff number is already taken. Reload the form to get a new one.")
        return value

    def validate_id_number(self, value):
        value = (value or "").strip()
        if value and Staff.objects.filter(id_number__iexact=value).exists():
            raise serializers.ValidationError("A staff member with this ID number already exists.")
        return value

    def validate_email(self, value):
        if not value:
            return value
        value = value.strip().lower()   # stored lowercase, so the login always matches
        if User.objects.filter(email__iexact=value, tenant_schema=connection.schema_name).exists():
            raise serializers.ValidationError(
                "A user with this email already exists. Please use a different email."
            )
        if TenantUser.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A staff member with this email already exists in this organisation."
            )
        return value

    def validate(self, attrs):
        role = attrs.get("role")
        branch = attrs.get("branch")

        from rest_framework.exceptions import PermissionDenied
        from staff.utils.access import admin_manage_guard
        request = self.context.get("request")
        error = admin_manage_guard(getattr(request, "tenant_user", None), None, new_role=role)
        if error:
            raise PermissionDenied(error)
        if role != "business_admin":
            attrs.pop("admin_restrictions", None)

        if role == "business_admin" and branch is not None:
            raise serializers.ValidationError(
                {"branch": "business_admin sees every branch and cannot be assigned to one."}
            )

        if role in BRANCH_SCOPED_ROLES and branch is None:
            if TenantFeatures.for_tenant().is_enabled("multi_branch"):
                raise serializers.ValidationError(
                    {"branch": "A branch is required for this role on your plan."}
                )

        return attrs

    def validate_phone_number(self, value):
        if not value:
            return value
        if User.objects.filter(phone_number=value, tenant_schema=connection.schema_name).exists():
            raise serializers.ValidationError(
                "A user with this phone number already exists. Please use a different phone number."
            )
        if TenantUser.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError(
                "A staff member with this phone number already exists in this organisation."
            )
        return value

    class Meta:
        model = Staff
        fields = [
            "first_name",
            "middle_name",
            "last_name",
            "phone_number",
            "email",
            "role",
            "branch",
            "job_title",
            "department",
            "employee_id",
            "id_number",
            "date_of_birth",
            "town",
            "landmark",
            "district",
            "county",
            "sub_county",
            "parish",
            "village",
            "profile_picture",
            "id_document_front",
            "id_document_back",
            "is_suspended",
            "permissions",
            "admin_restrictions",
        ]

    def create(self, validated_data):
        """
        All or nothing: the login, the staff profile and the photo upload are
        one transaction, so a failed photo upload can't leave a half-created
        staff member (login exists, profile doesn't, email/phone now "taken").
        Credentials are sent only once it's all saved.
        """
        from cloudinary.exceptions import Error as CloudinaryError
        try:
            with transaction.atomic():
                return self._create(validated_data)
        except CloudinaryError as exc:
            logger.warning("[StaffAdd] Photo upload failed: %s", exc)
            raise serializers.ValidationError({
                "profile_picture": "A photo or ID document couldn't be uploaded, so nothing was saved. "
                                   "Try a different file, or add the staff member without it.",
            })

    def _create(self, validated_data):
        role = validated_data.pop("role")
        branch = validated_data.pop("branch", None)
        permissions = validated_data.pop("permissions", None)
        admin_restrictions = validated_data.pop("admin_restrictions", None)
        if admin_restrictions is None:
            # Not sent: a new admin starts without the opt-in rights (payroll).
            from tenant_accounts.policy.role_policy import NEW_ADMIN_RESTRICTIONS
            admin_restrictions = list(NEW_ADMIN_RESTRICTIONS) if role == "business_admin" else []
        first_name = validated_data.get("first_name") or validated_data.pop("first_name", "")
        last_name = validated_data.get("last_name") or validated_data.pop("last_name", "")
        phone_number = validated_data.get("phone_number") or validated_data.pop("phone_number", "")
        email = validated_data.pop("email", None) or None
        middle_name = validated_data.pop("middle_name", "")

        # Pop these before passing to Staff.objects.create
        validated_data.pop("first_name", None)
        validated_data.pop("last_name", None)
        validated_data.pop("phone_number", None)

        password = _generate_password()

        # Race-condition guard: validate_email/validate_phone_number already
        # checked uniqueness, but a concurrent request could slip through
        # between validation and insert.
        schema = connection.schema_name
        if email and User.objects.filter(email__iexact=email, tenant_schema=schema).exists():
            raise serializers.ValidationError(
                {"email": "A user with this email already exists. Please use a different email."}
            )
        if phone_number and User.objects.filter(phone_number=phone_number, tenant_schema=schema).exists():
            raise serializers.ValidationError(
                {"phone_number": "A user with this phone number already exists. Please use a different phone number."}
            )

        # Create GlobalUser with generated password, scoped to this tenant
        user = User.objects.create(
            email=email,
            phone_number=phone_number,
            first_name=first_name,
            last_name=last_name,
            user_category="business_staff",
            must_change_password=True,
            tenant_schema=schema,
        )
        user.set_password(password)
        user.save(update_fields=["password"])

        # Use the submitted per-staff-member permissions if provided, otherwise
        # fall back to the role's defaults (preserves prior behavior for any
        # caller that doesn't customize permissions). allowed_apps/actions
        # are the legacy role-level lists — no longer what checks read.
        policy = ROLE_POLICY.get(role, {})
        if permissions is None:
            permissions = get_role_permission_defaults(role)

        # Create TenantUser
        tenant_user = TenantUser.objects.create(
            user=user,
            role=role,
            branch=branch,
            phone_number=phone_number,
            email=email,
            first_name=first_name,
            last_name=last_name,
            middle_name=middle_name,
            allowed_apps=policy.get("apps", []),
            allowed_actions=policy.get("actions", []),
            permissions=permissions,
            admin_restrictions=admin_restrictions,
        )

        # Create Staff
        staff = Staff.objects.create(
            tenant_user=tenant_user,
            **validated_data
        )

        # Audit — log who created this staff member
        try:
            request = self.context.get("request")
            if request:
                from tenantaudit.utils import log_audit
                performed_by = getattr(request.user, "email", "system")
                log_audit(
                    category="staff",
                    action="create",
                    user=request.user,
                    request=request,
                    content_object=staff,
                    metadata={
                        "new_staff_email": email,
                        "new_staff_role": role,
                        "employee_id": staff.employee_id,
                        "performed_by": performed_by,
                    },
                )
        except Exception as exc:
            logger.warning("[StaffAdd] Audit log failed: %s", exc)

        # Send credentials — best-effort, non-blocking, and only once saved.
        role_display = tenant_user.get_role_display()
        transaction.on_commit(lambda: _send_credentials_sms(phone_number, first_name, password))
        transaction.on_commit(lambda: _send_credentials_email(email, first_name, password, role_display=role_display))
        if role == "business_admin":
            from staff.services.admin_alerts import notify_admin_added
            notify_admin_added(tenant_user, actor=getattr(self.context.get("request"), "tenant_user", None))

        return staff
