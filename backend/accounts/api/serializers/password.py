from rest_framework import serializers
from django.contrib.auth.password_validation import validate_password


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField()
    new_password = serializers.CharField()

    def validate_new_password(self, value):
        validate_password(value)
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField()

    def validate_new_password(self, value):
        validate_password(value)
        return value


# ── Mobile app self-service reset (phone-based OTP) ───────────────────────
# Separate from the email+uid+token pair above, which is for web accounts.
# Members aren't required to have an email — phone is the identity key.

class PasswordResetOTPRequestSerializer(serializers.Serializer):
    phone_number = serializers.CharField()


class PasswordResetOTPConfirmSerializer(serializers.Serializer):
    phone_number = serializers.CharField()
    code = serializers.CharField()
    new_password = serializers.CharField()

    def validate_new_password(self, value):
        validate_password(value)
        return value


class DeleteAccountSerializer(serializers.Serializer):
    # Password, or — for clients who sign in with a PIN — their app PIN.
    password = serializers.CharField(required=False, allow_blank=True)
    pin = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs.get("password") and not attrs.get("pin"):
            raise serializers.ValidationError("Enter your password or PIN to confirm.")
        return attrs
