from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from staff.models.staff import Staff
from staff.utils.access import (
    admin_manage_guard, apply_suspension, last_active_admin_guard, last_admin_manager_guard,
)
from tenant_accounts.models.tenant_user import TenantUser
from branch.models import Branch
from settings.models.tenant_features import TenantFeatures
from staff.api.serializers.permissions_field import AdminRestrictionsField, PermissionsField

BRANCH_SCOPED_ROLES = ("branch_manager", "loan_officer", "agent")
STAFF_ROLE_CHOICES = [(value, label) for value, label in TenantUser.ROLE_CHOICES if value != "member"]

User = get_user_model()


class StaffUpdateSerializer(serializers.ModelSerializer):
    # TenantUser fields
    first_name = serializers.CharField(source="tenant_user.first_name", required=False)
    middle_name = serializers.CharField(source="tenant_user.middle_name", required=False, allow_blank=True)
    last_name = serializers.CharField(source="tenant_user.last_name", required=False)
    email = serializers.EmailField(source="tenant_user.user.email", required=False)
    phone_number = serializers.CharField(source="tenant_user.phone_number", required=False)
    branch = serializers.PrimaryKeyRelatedField(
        source="tenant_user.branch", queryset=Branch.objects.all(), required=False, allow_null=True
    )
    permissions = PermissionsField(source="tenant_user.permissions", required=False)
    admin_restrictions = AdminRestrictionsField(source="tenant_user.admin_restrictions", required=False)

    # Staff fields
    job_title = serializers.CharField(required=False)
    department = serializers.CharField(required=False, allow_blank=True)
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
    is_suspended = serializers.BooleanField(required=False)
    # Sign-in only (web and app); unlike suspension the account stays active.
    login_enabled = serializers.BooleanField(source="tenant_user.login_enabled", required=False)
    # Working hours (not for business admins): when they may be signed in.
    shift_enabled = serializers.BooleanField(source="tenant_user.shift_enabled", required=False)
    shift_start = serializers.TimeField(source="tenant_user.shift_start", required=False, format="%H:%M")
    shift_end = serializers.TimeField(source="tenant_user.shift_end", required=False, format="%H:%M")
    shift_days = serializers.ListField(
        source="tenant_user.shift_days", child=serializers.IntegerField(min_value=0, max_value=6), required=False,
    )

    # Read-only — needed for the staff detail view (this serializer backs
    # both the update endpoint and the GET detail endpoint). Without these
    # the detail page silently renders blank/"—" for role, full name, email,
    # branch, and last login even though the data exists on TenantUser.
    id = serializers.IntegerField(read_only=True)
    employee_id = serializers.CharField(read_only=True)
    full_name = serializers.SerializerMethodField()
    # Writable: the edit form sends it, and it used to be silently ignored.
    role = serializers.ChoiceField(source="tenant_user.role", choices=STAFF_ROLE_CHOICES, required=False)
    role_display = serializers.SerializerMethodField()
    # The TenantUser behind this staff record — clients and loans point at it.
    tenant_user_id = serializers.IntegerField(source="tenant_user.id", read_only=True)
    branch_name = serializers.CharField(source="tenant_user.branch.name", read_only=True, default=None)
    is_active = serializers.BooleanField(read_only=True)
    last_login = serializers.DateTimeField(source="tenant_user.user.last_login", read_only=True)
    date_joined = serializers.DateField(read_only=True)
    created_at = serializers.DateTimeField(source="tenant_user.created_at", read_only=True, default=None)
    updated_at = serializers.DateTimeField(source="tenant_user.updated_at", read_only=True, default=None)

    def get_full_name(self, obj):
        return obj.tenant_user.full_name

    def get_role_display(self, obj):
        return obj.tenant_user.get_role_display()

    class Meta:
        model = Staff
        fields = [
            "id",
            "tenant_user_id",
            "employee_id",
            "full_name",
            "first_name",
            "middle_name",
            "last_name",
            "email",
            "phone_number",
            "branch",
            "branch_name",
            "role",
            "role_display",
            "job_title",
            "department",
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
            "login_enabled",
            "shift_enabled",
            "shift_start",
            "shift_end",
            "shift_days",
            "is_active",
            "last_login",
            "date_joined",
            "created_at",
            "updated_at",
            "permissions",
            "admin_restrictions",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # What the staff member can actually do — a business_admin holds
        # every permission whatever is stored.
        data["permissions"] = instance.tenant_user.effective_permissions()
        # For the UI: whether the viewer may edit this person and their admin rights.
        request = self.context.get("request")
        actor = getattr(request, "tenant_user", None) if request else None
        tu = instance.tenant_user
        data["is_self"] = bool(actor and actor.pk == tu.pk)
        data["can_manage"] = admin_manage_guard(actor, tu) is None
        data["can_edit_admin_rights"] = bool(actor and actor.can_manage_admins and not data["is_self"])
        return data

    def validate_id_number(self, value):
        value = (value or "").strip()
        if value and self.instance and Staff.objects.filter(id_number__iexact=value).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError("Another staff member already has this ID number.")
        return value

    def _others(self):
        tu = self.instance.tenant_user
        return TenantUser.objects.exclude(pk=tu.pk), User.objects.filter(
            tenant_schema=connection.schema_name
        ).exclude(pk=tu.user_id)

    def validate_email(self, value):
        if not value or not self.instance:
            return value
        other_tus, other_users = self._others()
        if other_users.filter(email__iexact=value).exists() or other_tus.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Another user in this organisation already uses this email.")
        return value

    def validate_phone_number(self, value):
        if not value or not self.instance:
            return value
        other_tus, other_users = self._others()
        if other_users.filter(phone_number=value).exists() or other_tus.filter(phone_number=value).exists():
            raise serializers.ValidationError("Another user in this organisation already uses this phone number.")
        return value

    def _access_guards(self, attrs):
        tu = self.instance.tenant_user
        request = self.context.get("request")
        actor = getattr(request, "tenant_user", None) if request else None
        is_self = bool(actor and actor.pk == tu.pk)

        new_role = attrs.get("tenant_user", {}).get("role")
        role_after = new_role or tu.role

        # Another admin, or making someone an admin: needs "Manage other admins".
        error = admin_manage_guard(actor, tu, new_role=new_role if new_role != tu.role else None)
        if error:
            raise PermissionDenied(error)

        restrictions = attrs.get("tenant_user", {}).get("admin_restrictions")
        if restrictions is not None and list(restrictions) != list(tu.admin_restrictions or []):
            if is_self:
                raise serializers.ValidationError({"admin_restrictions": "You can't change your own admin rights."})
            if role_after != "business_admin":
                raise serializers.ValidationError({"admin_restrictions": "Admin rights only apply to admins."})
            if actor is None or not actor.can_manage_admins:
                raise PermissionDenied("Only an admin who can manage admins can change admin rights.")

        error = last_admin_manager_guard(tu, after_role=role_after, after_restrictions=restrictions)
        if error:
            raise serializers.ValidationError({"admin_restrictions" if restrictions is not None else "role": error})

        if new_role and new_role != tu.role:
            if is_self:
                raise serializers.ValidationError({"role": "You can't change your own role."})
            error = last_active_admin_guard(tu)
            if error:
                raise serializers.ValidationError({"role": error})

        shift = attrs.get("tenant_user", {})
        if "shift_days" in shift:
            shift["shift_days"] = sorted(set(shift["shift_days"]))
        start = shift.get("shift_start", tu.shift_start)
        end = shift.get("shift_end", tu.shift_end)
        if any(k in shift for k in ("shift_start", "shift_end")) and start == end:
            raise serializers.ValidationError({"shift_end": "The end time must differ from the start time."})
        if shift.get("shift_enabled", tu.shift_enabled) and "shift_days" in shift and not shift["shift_days"]:
            raise serializers.ValidationError({"shift_days": "Pick at least one working day, or switch working hours off."})
        shift_changed = any(k in shift and shift[k] != getattr(tu, k)
                            for k in ("shift_enabled", "shift_start", "shift_end", "shift_days"))
        if is_self and shift_changed and tu.role != "business_admin":
            raise serializers.ValidationError({"shift_enabled": "You can't change your own working hours."})

        if attrs.get("tenant_user", {}).get("login_enabled") is False and tu.login_enabled:
            if is_self:
                raise serializers.ValidationError({"login_enabled": "You can't switch off your own sign-in."})
            error = last_active_admin_guard(tu) or last_admin_manager_guard(tu, removing=True)
            if error:
                raise serializers.ValidationError({"login_enabled": error})

        if attrs.get("is_suspended") and not self.instance.is_suspended:
            if is_self:
                raise serializers.ValidationError({"is_suspended": "You can't suspend your own account."})
            error = last_active_admin_guard(tu) or last_admin_manager_guard(tu, removing=True)
            if error:
                raise serializers.ValidationError({"is_suspended": error})

    def validate(self, attrs):
        if self.instance:
            self._access_guards(attrs)

        tenant_user_data = attrs.get("tenant_user", {})
        if "branch" not in tenant_user_data:
            return attrs

        branch = tenant_user_data["branch"]
        # Validate against the role being saved, which may be changing too.
        role = tenant_user_data.get("role") or (self.instance.tenant_user.role if self.instance else None)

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

    def update(self, instance, validated_data):
        # ---- Update TenantUser fields ----
        tenant_user_data = validated_data.pop("tenant_user", {})
        tenant_user = instance.tenant_user
        became_admin = (tenant_user_data.get("role") == "business_admin" and tenant_user.role != "business_admin")
        if tenant_user_data.get("role") and tenant_user_data["role"] != "business_admin":
            tenant_user_data["admin_restrictions"] = []
        if tenant_user_data:
            auth_user = tenant_user.user
            for attr, value in tenant_user_data.items():
                if attr == "user":
                    # Email is the login identity — keep the auth user and the
                    # TenantUser copy (what lists/exports show) in sync.
                    email = value.get("email")
                    if email and auth_user:
                        auth_user.email = email
                        auth_user.save(update_fields=["email"])
                        tenant_user.email = email
                elif attr == "phone_number":
                    tenant_user.phone_number = value
                    if auth_user and auth_user.phone_number != value:
                        auth_user.phone_number = value
                        auth_user.save(update_fields=["phone_number"])
                else:
                    setattr(tenant_user, attr, value)
            tenant_user.save()

        # ---- Update Staff fields ----
        was_suspended = instance.is_suspended
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if instance.is_suspended != was_suspended:
            apply_suspension(instance, instance.is_suspended)

        if became_admin:
            from staff.services.admin_alerts import notify_admin_added
            request = self.context.get("request")
            notify_admin_added(tenant_user, actor=getattr(request, "tenant_user", None), promoted=True)

        return instance
