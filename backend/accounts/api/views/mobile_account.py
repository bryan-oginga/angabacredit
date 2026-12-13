"""
Account endpoints used only by the mobile app: phone-OTP password reset
(the app has no tenant subdomain, so these run under X-Tenant: public and
find the account by phone) and self-service account deletion, which Google
Play requires for any app that lets users sign in.
"""
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.api.serializers.password import (
    DeleteAccountSerializer,
    PasswordResetOTPConfirmSerializer,
    PasswordResetOTPRequestSerializer,
)
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated


class PasswordResetOTPRequestView(APIView):
    """
    POST /api/v1/auth/password/reset-otp/request/   (X-Tenant: public)
    Body: {"phone_number": "..."}

    Always the same generic response whether or not the phone is
    registered, so it can't be used to find out who has an account.
    """
    permission_classes = [AllowAny]
    throttle_scope = "password_reset_request"

    def post(self, request):
        serializer = PasswordResetOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from accounts.services.password_reset_service import PasswordResetService
        try:
            result = PasswordResetService.request_reset(serializer.validated_data["phone_number"])
        except ValidationError as e:
            return Response({"error": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)


class PasswordResetOTPConfirmView(APIView):
    """
    POST /api/v1/auth/password/reset-otp/confirm/   (X-Tenant: public)
    Body: {"phone_number": "...", "code": "123456", "new_password": "..."}
    """
    permission_classes = [AllowAny]
    throttle_scope = "password_reset_confirm"

    def post(self, request):
        serializer = PasswordResetOTPConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from accounts.services.password_reset_service import PasswordResetService
        try:
            PasswordResetService.confirm_reset(
                serializer.validated_data["phone_number"],
                serializer.validated_data["code"],
                serializer.validated_data["new_password"],
            )
        except ValidationError as e:
            return Response({"error": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"message": "Password reset successful."}, status=status.HTTP_200_OK)


class DeleteAccountView(APIView):
    """
    POST /api/v1/auth/delete-account/
    Body: {"password": "..."}  or  {"pin": "1234"} (clients who sign in with a PIN)

    The signed-in user deletes their OWN app account. Re-entering the
    password stops a one-tap deletion from an unlocked, unattended phone.
    See AccountDeletionService for what is deleted and what the lending
    institution keeps.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile]
    throttle_scope = "delete_account"

    def post(self, request):
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        tenant_user = request.user.tenant_profile
        password = serializer.validated_data.get("password")
        pin = serializer.validated_data.get("pin")
        if password:
            if not request.user.check_password(password):
                return Response({"error": "Incorrect password."}, status=status.HTTP_400_BAD_REQUEST)
        elif not (tenant_user.has_pin and tenant_user.check_pin(pin)):
            # check_pin counts the try toward the PIN lockout.
            return Response({"error": "Incorrect PIN."}, status=status.HTTP_400_BAD_REQUEST)

        if tenant_user.role == "business_admin":
            from tenant_accounts.models import TenantUser
            other_admins = TenantUser.objects.filter(role="business_admin", is_active=True).exclude(pk=tenant_user.pk)
            if not other_admins.exists():
                # Deleting the only admin would leave nobody able to manage
                # the institution.
                return Response(
                    {"error": "You're the only admin. Make another staff member an admin first, "
                              "or contact LendPoint support."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        from accounts.services.account_deletion_service import AccountDeletionService
        AccountDeletionService.delete_own_account(tenant_user)

        return Response({"message": "Your account has been deleted."}, status=status.HTTP_200_OK)


class MemberJoinRequestView(APIView):
    """
    GET  /api/v1/auth/join/?organization_code=482913   (X-Tenant: public)
         → {"organization_name": ...} so the app can show who you're joining.
    POST /api/v1/auth/join/   (X-Tenant: public)
         Body: {"organization_code", "first_name", "last_name", "phone_number"}

    The app's lean sign-up. The app has no subdomain, so the institution is
    found by its organization code. Creates the same PENDING client the web
    /register form does (members.api.views.public_registration): no password,
    no SMS. Staff complete the profile (ID, KYC, documents) and activate —
    that sends the login details by SMS. Nothing here involves a loan.
    Only works while the institution's "Allow self-registration" is on.
    """
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "public_member_registration"

    CLOSED = "This organization isn't accepting sign-ups in the app. Please contact them directly."
    NOT_FOUND = "We couldn't find an organization with that code. Check the code with your institution."

    def _tenant_for(self, code):
        from django.db import connection
        from django_tenants.utils import get_public_schema_name
        from clients.models.client import Client

        if connection.schema_name != get_public_schema_name():
            return None, Response({"error": "This endpoint requires the X-Tenant: public header."},
                                  status=status.HTTP_400_BAD_REQUEST)
        code = (code or "").strip().upper()
        client = Client.objects.filter(organization_code=code).first() if code else None
        if client is None or not client.is_active or client.status == Client.Status.SUSPENDED:
            return None, Response({"error": self.NOT_FOUND}, status=status.HTTP_404_NOT_FOUND)
        connection.set_tenant(client)
        return client, None

    def get(self, request):
        client, err = self._tenant_for(request.query_params.get("organization_code"))
        if err:
            return err
        from members.services.member_approval import self_registration_enabled
        return Response({"organization_name": client.organization_name, "enabled": self_registration_enabled()})

    def post(self, request):
        from members.api.views.public_registration import (
            REGISTRATION_MESSAGE, PublicRegistrationSerializer, register_pending_member,
        )
        from members.models.member import Member
        from members.services.member_approval import self_registration_enabled

        client, err = self._tenant_for(request.data.get("organization_code"))
        if err:
            return err
        if not self_registration_enabled():
            return Response({"error": self.CLOSED}, status=status.HTTP_403_FORBIDDEN)

        # Already a client (onboarded on the web, or signed up before)? Tell
        # them what to do instead of a bare "already registered".
        from members.utils.normalize_phone import normalize_phone
        phone = normalize_phone(str(request.data.get("phone_number", "")))
        existing = Member.objects.select_related("tenant_user").filter(tenant_user__phone_number=phone).first()
        if existing is not None:
            org = client.organization_name
            if existing.is_activated:
                message = (f"You already have an account with {org}. Sign in with your phone number, "
                           "or tap Forgot password to get a new password by SMS.")
            elif existing.deactivated_at:
                message = f"Your account with {org} is not active. Please contact {org}."
            else:
                message = f"You've already signed up with {org}. Your registration is waiting for their approval."
            return Response({"error": message, "code": "already_registered"}, status=status.HTTP_409_CONFLICT)

        # Lean form: name + phone only. Everything else (ID, documents,
        # next of kin) is completed by the institution's staff.
        payload = {k: request.data.get(k, "") for k in ("first_name", "last_name", "phone_number")}
        serializer = PublicRegistrationSerializer(data=payload)
        if not serializer.is_valid():
            first = next(iter(serializer.errors.values()))[0]
            return Response({"error": str(first), "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        try:
            register_pending_member(serializer.validated_data, Member.RegistrationSource.MOBILE_SELF)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"activated": False, "organization_name": client.organization_name,
             "message": REGISTRATION_MESSAGE},
            status=status.HTTP_201_CREATED,
        )
