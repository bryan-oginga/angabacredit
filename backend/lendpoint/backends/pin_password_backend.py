from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
from django.db import connection

User = get_user_model()


class PINOrPasswordBackend(ModelBackend):
    """
    Supports:
    - email + password (web)
    - email/phone + PIN (mobile)
    """

    def authenticate(self, request, username=None, password=None, pin=None, **kwargs):
        # SimpleJWT's own TokenObtainSerializer.validate() calls
        # authenticate() with the credential passed under USERNAME_FIELD
        # (e.g. email=<value>), never literally as username= — only our
        # own manual authenticate() call in login.py, and Django's
        # AuthenticationForm (super-admin login), pass username=
        # explicitly. Without this fallback (which Django's own
        # ModelBackend implements), every SimpleJWT-driven login
        # resolves username=None and fails regardless of credentials.
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)

        if not username:
            return None

        # Find user by email or phone, scoped to the current tenant schema
        # (APITenantMiddleware already resolves it before auth runs).
        user = User.objects.get_for_login(email=username, schema_name=connection.schema_name)

        if not user:
            user = User.objects.get_for_login(phone_number=username, schema_name=connection.schema_name)

        if not user:
            return None

        # 🔐 Password login (Web)
        if password:
            if not user.check_password(password):
                return None

        # 🔢 PIN login (Mobile)
        elif pin:
            if not hasattr(user, "profile") or user.profile.pin != pin:
                return None

        else:
            return None  # Neither password nor PIN provided

        # Final check (active user, etc.)
        if not self.user_can_authenticate(user):
            return None

        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None