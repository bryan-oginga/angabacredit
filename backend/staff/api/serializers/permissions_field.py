import json

from rest_framework import serializers

from tenant_accounts.policy.role_policy import clean_admin_restrictions, clean_permissions


class PermissionsField(serializers.Field):
    """
    {module: [actions]} — see PERMISSION_CATALOG. The staff forms post
    multipart (they carry photos), so the map arrives as a JSON string;
    a plain JSON body sends it as an object. Both are accepted.
    """

    def to_internal_value(self, data):
        if isinstance(data, str):
            try:
                data = json.loads(data or "{}")
            except ValueError:
                raise serializers.ValidationError("Permissions must be valid JSON.")
        if isinstance(data, dict):
            # effective_permissions() shows a business admin's "Manage other admins" right as
            # admins: ["manage"]. It lives in admin_restrictions, not here, so the edit form
            # sending it back must not fail the save.
            data = {k: v for k, v in data.items() if k != "admins"}
        try:
            return clean_permissions(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def to_representation(self, value):
        return value or {}


class AdminRestrictionsField(serializers.Field):
    """["loans.disburse", …], the rights taken away from a business admin (ADMIN_RIGHTS)."""

    def to_internal_value(self, data):
        try:
            return clean_admin_restrictions(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def to_representation(self, value):
        return list(value or [])
