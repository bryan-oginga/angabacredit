from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import AuthenticationFailed
from rest_framework import status
from django.db import connection
from django_tenants.utils import get_public_schema_name, get_tenant_model

from accounts.models import GlobalUser
from accounts.api.serializers.login import TenantTokenObtainPairSerializer
from accounts.services.login_otp_service import LoginOTPDeliveryError, LoginOTPService, LoginOTPRateLimited

from accounts.services.mobile_session import MOBILE_APP_DISABLED, access_error, issue_session  # noqa: F401

GENERIC_FAILURE = "Incorrect phone/email or password. Please check and try again."


class IdentityLoginView(APIView):
    """
    POST /api/v1/auth/identity-login/   (header X-Tenant: public)
    Body: {"identifier": "<phone or email>", "password": "...", "channel": "MOBILE"}

    Login for the mobile app, which has no subdomain and so no X-Tenant
    to send. Searches GlobalUser (one shared table) for tenant accounts
    matching the identifier, checks the password against each, and in the
    normal case of exactly one match issues the same JWT shape as the web
    login. Same identifier+password in more than one lender → 300 with
    the list, and the app asks which one.

    Staff/admin roles still get the second factor: instead of tokens the
    response is {"otp_required": true, "login_ref": ...}, and the app
    completes the login through LoginOTPVerifyView (which restores the
    tenant from the login_ref, so it can be called with X-Tenant: public).
    """

    permission_classes = [AllowAny]
    throttle_scope = "identity_login"

    def post(self, request):
        if connection.schema_name != get_public_schema_name():
            return Response(
                {"error": "This endpoint requires the X-Tenant: public header."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        identifier = str(request.data.get("identifier", "")).strip()
        password = request.data.get("password")
        channel = str(request.data.get("channel", "MOBILE")).strip().upper()

        if not identifier or not password:
            return Response(
                {"error": "Phone/email and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if channel not in ("MOBILE", "WEB"):
            return Response(
                {"error": "channel must be 'MOBILE' or 'WEB'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        candidates = GlobalUser.objects.find_candidates_for_identity_login(identifier)
        matches = [c for c in candidates if c.is_active and c.check_password(password)]

        if not matches:
            # Same message whether or not the identifier exists — this
            # endpoint must not reveal which phones/emails are registered.
            raise AuthenticationFailed(GENERIC_FAILURE)

        TenantModel = get_tenant_model()

        if len(matches) > 1:
            tenants = TenantModel.objects.filter(
                schema_name__in=[m.tenant_schema for m in matches]
            )
            return Response(
                {
                    "ambiguous": True,
                    "message": "This account is linked to more than one organization. Choose one to continue.",
                    "organizations": [
                        {"schema_name": t.schema_name, "organization_name": t.organization_name}
                        for t in tenants
                    ],
                },
                status=status.HTTP_300_MULTIPLE_CHOICES,
            )

        user = matches[0]

        try:
            tenant = TenantModel.objects.get(schema_name=user.tenant_schema)
        except TenantModel.DoesNotExist:
            raise AuthenticationFailed("Account configuration error. Contact support.")

        # From here on, the same state APITenantMiddleware would have set up
        # from an X-Tenant header — so the web serializer's helpers apply.
        connection.set_tenant(tenant)
        serializer = TenantTokenObtainPairSerializer(context={"request": request})

        error = access_error(serializer, user, tenant, channel)
        if error:
            raise AuthenticationFailed(error)

        if serializer._requires_otp(user):
            try:
                login_ref = LoginOTPService.request_otp(user)
            except LoginOTPDeliveryError:
                return Response(
                    {"detail": "We couldn't send your login code right now. Please try again in a few minutes."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            except LoginOTPRateLimited:
                return Response(
                    {"detail": "Too many login codes requested. Please wait an hour and try again."},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            serializer._log_attempt("login_otp_requested", success=True, user=user)
            return Response(
                {
                    "otp_required": True,
                    "login_ref": login_ref,
                    "otp_dual": LoginOTPService.pending_is_dual(login_ref),
                    "message": "Enter the code sent to your email and phone.",
                },
                status=status.HTTP_200_OK,
            )

        return Response(issue_session(serializer, user, channel), status=status.HTTP_200_OK)
