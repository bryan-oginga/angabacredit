from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework.exceptions import AuthenticationFailed
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import update_last_login
from django.db import connection
from django_tenants.utils import get_public_schema_name
from accounts.services.login_otp_service import LoginOTPService, LoginOTPRequired
from lendpoint.common.security_alerts import SecurityAlertService
from publicaudit.utils import get_client_ip

# Deliberately NOT named/labeled anything email/confirm/password-shaped —
# an earlier version was named "hp_confirm_email" with a "Confirm Email"
# label, which Chrome's autofill heuristics matched against the real email
# field next to it and silently filled with the saved address on every
# login, permanently 401ing every real user (see incident: both tenant and
# super-admin logins were blocked in production by this, not by bad
# credentials). "website" is the standard honeypot name for this exact
# reason — it doesn't match any browser autofill category on a login form.
# Real users never see or fill it — the frontend renders it off-screen (not
# display:none, since some bots skip hidden inputs) with no label and
# autocomplete/tabindex disabled. Any non-empty value here means whatever
# submitted the form filled every input blindly, which a human never does.
HONEYPOT_FIELD = "hp_website"


class TenantTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Works for both public (superadmin) and tenant schema users.
    Schema is already set by APITenantMiddleware before this runs.
    No schema_context switching needed.
    """

    def _log_attempt(self, action, success, user=None, metadata=None):
        """
        Record the attempt to PublicAuditLog (public schema) or
        TenantAuditLog (tenant schema) depending on where this login is
        happening — mirrors RequestAuditMiddleware's split. Must never
        block the actual auth flow, so failures here are swallowed.
        """
        try:
            request = self.context.get("request")
            if connection.schema_name == get_public_schema_name():
                from publicaudit.utils import log_access
            else:
                from tenantaudit.utils import log_access
            log_access(user=user, action=action, request=request, success=success, metadata=metadata)
        except Exception:
            pass

    def _axes_locked_out(self, email):
        request = self.context.get("request")
        if request is None or not getattr(settings, "AXES_ENABLED", False):
            return False
        try:
            from axes.handlers.proxy import AxesProxyHandler
            return AxesProxyHandler.is_locked(request, {"username": email})
        except Exception:
            return False

    def _tries_left(self, email):
        """Wrong passwords left before axes pauses this login, or None."""
        request = self.context.get("request")
        if request is None or not getattr(settings, "AXES_ENABLED", False):
            return None
        try:
            from axes.handlers.proxy import AxesProxyHandler
            failures = AxesProxyHandler.get_failures(request, {"username": email})
            return max(settings.AXES_FAILURE_LIMIT - failures, 0)
        except Exception:
            return None

    def _check_honeypot(self, request, email):
        if request is None:
            return
        honeypot_value = request.data.get(HONEYPOT_FIELD)
        if not honeypot_value:
            return

        ip = get_client_ip(request)
        self._log_attempt(
            "honeypot_triggered", success=False,
            metadata={"email": email, "honeypot_value": str(honeypot_value)[:200]},
        )
        SecurityAlertService.alert(
            "Login honeypot triggered",
            f"Hidden form field was filled in — almost certainly a bot, not a "
            f"real user. IP={ip} attempted_email={email}",
            key=ip or "unknown",
        )
        # Same generic message a real bad-credentials attempt gets — never
        # tell the caller their request was recognized as automated.
        raise AuthenticationFailed(
            "Incorrect email  or password. Please check  and try again."
        )

    def validate(self, attrs):
        email    = attrs.get("email")
        password = attrs.get("password")

        self._check_honeypot(self.context.get("request"), email)

        if not email or not password:
            raise AuthenticationFailed("Email and password are required.")

        # Check if the user account exists first, so we can give a more specific error.
        User = get_user_model()
        existing_user = User.objects.get_for_login(email=email, schema_name=connection.schema_name)
        if existing_user is None:
            self._log_attempt("login", success=False, metadata={"email": email, "reason": "no_account"})
            raise AuthenticationFailed(
                "Incorrect email  or password. Please check  and try again."
            )

        if not existing_user.is_active:
            self._log_attempt("login", success=False, user=existing_user, metadata={"reason": "deactivated"})
            raise AuthenticationFailed("This account has been deactivated. Contact your administrator.")

        # authenticate() hits whatever schema is currently set —
        # public for superadmin, tenant schema for tenant users
        user = authenticate(
            request=self.context.get("request"),
            username=email,
            password=password,
        )

        if user is None:
            # authenticate() swallows django-axes' lockout (PermissionDenied)
            # and returns None, which would otherwise read as a wrong password
            # — and every retry restarts the cool-off, so even the right
            # password keeps "failing" with no hint why.
            if self._axes_locked_out(email):
                self._log_attempt("login", success=False, user=existing_user, metadata={"reason": "locked_out"})
                raise AuthenticationFailed(settings.AXES_COOLOFF_MESSAGE)
            self._log_attempt("login", success=False, user=existing_user, metadata={"reason": "bad_credentials"})
            # Warn before the pause kicks in, and point to the way out —
            # several owners (2026-12-06) kept retrying until locked out.
            left = self._tries_left(email)
            if left is not None and 0 < left <= 2:
                raise AuthenticationFailed(
                    f"Incorrect password. {left} {'try' if left == 1 else 'tries'} left before your "
                    f"account is paused for an hour. Not sure of your password? Tap \"Forgot password\" "
                    f"to set a new one."
                )
            raise AuthenticationFailed(
                "Incorrect email  or password. Please check  and try again."
            )

        if not user.is_active:
            self._log_attempt("login", success=False, user=user, metadata={"reason": "inactive"})
            raise AuthenticationFailed("This account is inactive. Contact support.")

        if connection.schema_name != get_public_schema_name():
            tenant_user = getattr(user, "tenant_profile", None)
            blocked = tenant_user.sign_in_block_message() if tenant_user is not None else None
            if blocked:
                reason = "login_disabled" if tenant_user.login_blocked else "outside_working_hours"
                self._log_attempt("login", success=False, user=user, metadata={"reason": reason})
                raise AuthenticationFailed(blocked)
            member_profile = self._get_member_profile(user)
            if member_profile is not None and not member_profile.can_use_web():
                self._log_attempt("login", success=False, user=user, metadata={"reason": "web_channel_disabled"})
                raise AuthenticationFailed(
                    "Web access has been disabled for your account. Contact your administrator."
                )

        # ── Second factor for admin/staff logins ────────────────────────
        # Super-admin (public schema) and any tenant role other than
        # "member" must verify a one-time code (sent to email + SMS) before
        # tokens are issued — a business_admin/chair/treasurer session (or
        # a super-admin one) is a much higher-value target than a member's
        # own read-mostly account. Raising here — rather than returning a
        # different-shaped payload — lets the view (LoginView.post) catch
        # it distinctly from a normal ValidationError/AuthenticationFailed.
        if self._requires_otp(user):
            login_ref = LoginOTPService.request_otp(user)
            self._log_attempt("login_otp_requested", success=True, user=user)
            raise LoginOTPRequired(login_ref, dual=LoginOTPService.pending_is_dual(login_ref))

        data = super().validate(attrs)

        self._log_attempt("login", success=True, user=user)

        data["schema"] = connection.schema_name
        data["user"] = self._build_user_payload(user)

        return data

    def _requires_otp(self, user) -> bool:
        # Local development only (settings/dev.py): no login code.
        if getattr(settings, "LOGIN_OTP_DISABLED", False) and settings.DEBUG:
            return False
        if connection.schema_name == get_public_schema_name():
            # Every platform-level login (admin.lendpoint.africa) needs the
            # code — superusers and platform_staff alike. Was superuser-only,
            # which let a platform_staff password alone mint tokens.
            return True

        try:
            profile = user.tenant_profile
            # Self-service — each staff/admin can turn this off for their
            # own account from Profile → Security (TenantUser.otp_login_enabled).
            return profile.role != "member" and profile.otp_login_enabled
        except Exception:
            # No TenantUser profile at all (shouldn't happen for a tenant
            # schema login, but fail closed rather than skip the factor).
            return True

    def _build_user_payload(self, user):
        schema = connection.schema_name
        payload = {
            "id":                   user.id,
            "email":                user.email,
            "is_superuser":         user.is_superuser,
            "is_staff":             user.is_staff,
            "must_change_password": getattr(user, "must_change_password", False),
        }
        if schema != "public":
            payload["tenant_profile"] = self._get_tenant_profile(user)
        return payload

    def _get_member_profile(self, user):
        """
        Returns the Member profile for a tenant user, or None for staff/
        non-member accounts. Used to enforce per-member channel lockout
        (MemberAccessChannel) before issuing a token.
        """
        from tenant_accounts.models import TenantUser
        from members.models.member import Member

        try:
            tenant_user = user.tenant_profile
        except TenantUser.DoesNotExist:
            return None

        try:
            return tenant_user.member_profile
        except Member.DoesNotExist:
            return None

    def _get_tenant_profile(self, user):
        """
        TenantUser is in the same schema as the auth user now.
        Plain ORM query — no schema_context needed.
        """
        from tenant_accounts.models import TenantUser

        # ✅ OneToOneField now — use the reverse accessor
        try:
            tenant_user = user.tenant_profile
        except TenantUser.DoesNotExist:
            return None

        return {
            "staff_id":            tenant_user.staff_id,
            "role":                tenant_user.role,
            "role_display":        tenant_user.get_role_display(),
            "allowed_apps":        tenant_user.allowed_apps,
            "allowed_actions":     tenant_user.allowed_actions,
            "permissions":         tenant_user.effective_permissions(),
            "admin_restrictions": list(tenant_user.admin_restrictions or []) if tenant_user.role == "business_admin" else [],
            "is_active":           tenant_user.is_active,
            "first_name":          tenant_user.first_name,
            "last_name":           tenant_user.last_name,
            "must_change_password": getattr(tenant_user.user, "must_change_password", False),
        }

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        schema = connection.schema_name

        token["email"]  = user.email
        token["schema"] = schema
        token["is_superuser"] = user.is_superuser
        # Which client this session belongs to — TenantJWTAuthentication
        # checks the member's matching access channel on every request.
        # The mobile app's IdentityLoginView overrides this with "MOBILE".
        token["channel"] = "WEB"

        # Optional: add role if in tenant schema
        if schema != "public" and hasattr(user, "tenant_profile"):
            token["role"] = user.tenant_profile.role

        return token

    @classmethod
    def build_success_response(cls, user):
        """
        Builds the exact same {"refresh", "access", "schema", "user"} shape
        as a direct (non-OTP) login. Used by LoginOTPVerifyView once a code
        is confirmed, so the frontend gets an identical response regardless
        of which path issued the tokens.

        A direct login updates last_login via simplejwt's own validate()
        (gated by settings.SIMPLE_JWT["UPDATE_LAST_LOGIN"]). This OTP path
        bypasses that validate() entirely, so it must bump last_login itself
        — otherwise every staff/admin account (OTP is on by default for all
        non-member roles) shows "Never" logged in forever regardless of
        actual usage.
        """
        refresh = cls.get_token(user)
        update_last_login(None, user)
        return {
            "refresh": str(refresh),
            "access":  str(refresh.access_token),
            "schema":  connection.schema_name,
            "user":    cls()._build_user_payload(user),
        }