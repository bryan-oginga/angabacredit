from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView

from accounts.api.serializers.login import TenantTokenObtainPairSerializer
from accounts.services.login_otp_service import (
    LoginOTPDeliveryError, LoginOTPRateLimited, LoginOTPRequired, LoginOTPService,
)


class LoginView(TokenObtainPairView):
    serializer_class = TenantTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except LoginOTPRequired as exc:
            # Credentials were correct, but this account's role requires a
            # second factor — see TenantTokenObtainPairSerializer._requires_otp.
            # No tokens issued yet; the frontend must call
            # LoginOTPVerifyView with this login_ref + the code just sent.
            return Response(
                {
                    "otp_required": True,
                    "login_ref": exc.login_ref,
                    # dual: two different codes, one by email and one by SMS,
                    # both required (platform admin logins).
                    "otp_dual": exc.dual,
                    "message": (
                        "Enter the code sent to your email AND the code sent to your phone."
                        if exc.dual else
                        "Enter the code sent to your email and phone."
                    ),
                },
                status=status.HTTP_200_OK,
            )
        except LoginOTPRateLimited:
            return Response(
                {"detail": "Too many login codes requested. Please wait an hour and try again."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except LoginOTPDeliveryError:
            # Correct password, but neither email nor SMS could deliver the
            # code (provider outage / misconfiguration). A clear, retryable
            # message — not a 500 the login page shows as "check your credentials".
            return Response(
                {"detail": "We couldn't send your login code right now. Please try again in a few minutes."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class LoginOTPVerifyView(APIView):
    """
    POST /api/v1/auth/login/verify-otp/
    Body: {"login_ref": "...", "code": "123456"}

    Second step of the flow LoginView starts when otp_required is
    returned. Returns the exact same {"refresh","access","schema","user"}
    shape a direct login would have — see
    TenantTokenObtainPairSerializer.build_success_response.
    """
    permission_classes = [AllowAny]
    throttle_scope = "login_otp_confirm"

    def post(self, request):
        login_ref = request.data.get("login_ref")
        code = request.data.get("code")
        sms_code = request.data.get("sms_code")  # dual (platform admin) logins only

        if not login_ref or not code:
            return Response(
                {"error": "login_ref and code are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = LoginOTPService.verify_otp(login_ref, str(code), None if sms_code is None else str(sms_code))
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        data = TenantTokenObtainPairSerializer.build_success_response(user)
        return Response(data, status=status.HTTP_200_OK)
