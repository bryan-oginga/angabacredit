from rest_framework import serializers
from staff.models.staff import Staff
from tenant_accounts.models.tenant_user import TenantUser


class StaffListSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source="tenant_user.first_name", read_only=True)
    middle_name = serializers.CharField(source="tenant_user.middle_name", read_only=True)
    last_name = serializers.CharField(source="tenant_user.last_name", read_only=True)
    email = serializers.CharField(source="tenant_user.email", read_only=True)
    phone_number = serializers.CharField(source="tenant_user.phone_number", read_only=True)
    role = serializers.CharField(source="tenant_user.role", read_only=True)
    role_display = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    branch_id = serializers.IntegerField(source="tenant_user.branch_id", read_only=True)
    branch_name = serializers.CharField(source="tenant_user.branch.name", read_only=True, default=None)
    is_active = serializers.BooleanField(read_only=True)
    login_enabled = serializers.BooleanField(source="tenant_user.login_enabled", read_only=True)
    last_login = serializers.DateTimeField(source="tenant_user.user.last_login", read_only=True)
    # Staff.profile_picture is a CloudinaryField: as a plain model field DRF
    # sends its storage path ("image/upload/v…/x.jpg"), which no <img> can load.
    profile_picture = serializers.SerializerMethodField()

    class Meta:
        model = Staff
        fields = [
            "id",
            "employee_id",
            "full_name",
            "first_name",
            "middle_name",
            "last_name",
            "email",
            "phone_number",
            "role",
            "role_display",
            "branch_id",
            "branch_name",
            "job_title",
            "department",
            "date_joined",
            "profile_picture",
            "is_suspended",
            "login_enabled",
            "is_active",
            "last_login",
        ]

    def get_role_display(self, obj):
        return obj.tenant_user.get_role_display()

    def get_profile_picture(self, obj):
        pic = obj.profile_picture or getattr(obj.tenant_user, "profile_picture", None)
        if not pic:
            return None
        try:
            url = pic.build_url(secure=True) if hasattr(pic, "build_url") else pic.url
        except Exception:
            return None
        request = self.context.get("request")
        if url and not url.startswith("http") and request:
            url = request.build_absolute_uri(url)
        return url or None

    def get_full_name(self, obj):
        return obj.tenant_user.full_name
