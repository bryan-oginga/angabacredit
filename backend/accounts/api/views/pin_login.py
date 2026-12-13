"""
Mobile app PIN sign-in for clients — see accounts.services.pin_login_service.

    POST /api/v1/auth/pin/start/    {phone, forgot?} → {ref, next: code|pin}  X-Tenant: public
    POST /api/v1/auth/pin/reverify/ {device_token} → {ref, phone_masked}     X-Tenant: public
    POST /api/v1/auth/pin/login-phone/ {phone, pin, device_name?}  (code switched off) X-Tenant: public
    POST /api/v1/auth/pin/verify/   {ref, code, schema?, device_name?}  X-Tenant: public
    POST /api/v1/auth/pin/set/      {device_token, pin}             X-Tenant: public
    POST /api/v1/auth/pin/login/    {device_token, pin}             X-Tenant: public
    POST /api/v1/auth/pin/enroll/   {device_name?}   signed in (password session)

Errors are {"detail", "code"} — the app acts on `code`: device_unknown /
reset_required / verify_again → phone-number flow; locked → wait; wrong_pin
→ try again (attempts_left).
"""
from django.db import connection
from django_tenants.utils import get_public_schema_name
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.services.pin_login_service import PinLoginError, PinLoginService


def _public_only():
    if connection.schema_name != get_public_schema_name():
        return Response({"detail": "This endpoint requires the X-Tenant: public header.", "code": "invalid"},
                        status=status.HTTP_400_BAD_REQUEST)
    return None


def _run(fn, *args, **kwargs):
    try:
        return Response(fn(*args, **kwargs), status=status.HTTP_200_OK)
    except PinLoginError as exc:
        return Response(exc.as_response_data(), status=exc.status)


class PinStartView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login_start"

    def post(self, request):
        return _public_only() or _run(PinLoginService.start, request.data.get("phone"),
                                      forgot=bool(request.data.get("forgot")))


class PinVerifyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login_verify"

    def post(self, request):
        d = request.data
        return _public_only() or _run(
            PinLoginService.verify, request, d.get("ref"), d.get("code"),
            schema=d.get("schema") or None, label=str(d.get("device_name") or ""),
        )


class PinSetView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login_verify"

    def post(self, request):
        return _public_only() or _run(PinLoginService.set_pin, request,
                                      request.data.get("device_token"), request.data.get("pin"))


class PinLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login"

    def post(self, request):
        return _public_only() or _run(PinLoginService.login, request,
                                      request.data.get("device_token"), request.data.get("pin"))


class PinReverifyView(APIView):
    """A trusted phone due for a fresh code (long break): text it to the device's own number."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login_start"

    def post(self, request):
        return _public_only() or _run(PinLoginService.reverify, request.data.get("device_token"))


class PinPhoneLoginView(APIView):
    """Organizations with the sign-in code off: phone number + PIN."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "pin_login"

    def post(self, request):
        d = request.data
        return _public_only() or _run(PinLoginService.login_with_phone, request, d.get("phone"), d.get("pin"),
                                      label=str(d.get("device_name") or ""))


class PinEnrollView(APIView):
    """A client signed in with their password sets up a PIN on this phone (no SMS needed)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        return _run(PinLoginService.enroll, request.user, label=str(request.data.get("device_name") or ""))
