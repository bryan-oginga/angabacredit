from rest_framework import serializers

from tenant_accounts.models.tenant_user import TenantUser


class LoanOfficerOptionSerializer(serializers.ModelSerializer):
    """Lightweight shape for the 'assign officer' dropdown — not the full staff detail."""
    name = serializers.CharField(source="full_name", read_only=True)
    branch_id = serializers.IntegerField(read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    role_label = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = TenantUser
        fields = ["id", "staff_id", "name", "branch_id", "branch_name", "role_label"]
