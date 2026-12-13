from rest_framework import serializers

from branch.models import Branch
from branch.utils import MAIN_BRANCH_CODE


class BranchSerializer(serializers.ModelSerializer):
    # Branch.staff (related_name on TenantUser.branch) covers every role,
    # including members — split the two out so the UI isn't misleading.
    staff_count = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    is_main = serializers.SerializerMethodField()

    class Meta:
        model = Branch
        fields = [
            "id", "name", "code", "address", "is_active",
            "staff_count", "member_count", "is_main", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_is_main(self, obj):
        return obj.code == MAIN_BRANCH_CODE

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is not None and self.instance.code == MAIN_BRANCH_CODE:
            if attrs.get("code", MAIN_BRANCH_CODE) != MAIN_BRANCH_CODE:
                raise serializers.ValidationError({"code": "The Main Branch's code can't be changed (you can rename it)."})
            if attrs.get("is_active") is False:
                raise serializers.ValidationError({"is_active": "The Main Branch can't be deactivated."})
        elif attrs.get("code") == MAIN_BRANCH_CODE:
            raise serializers.ValidationError({"code": f"{MAIN_BRANCH_CODE} is reserved for the Main Branch."})
        return attrs

    def get_staff_count(self, obj):
        return obj.staff.exclude(role="member").count()

    def get_member_count(self, obj):
        return obj.staff.filter(role="member").count()
