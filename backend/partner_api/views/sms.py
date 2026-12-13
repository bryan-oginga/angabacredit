"""
POST /api/v1/partner/sms/ — send one SMS through the organisation's own SMS
setup (their gateway, or LendPoint's account with their sender ID and units).
Built for a lender's website texting sign-in codes to people who aren't
clients yet (Coffers Credit, 2026-12-09).

Kenyan mobile numbers only, at most MAX_LENGTH characters, and a per-number
limit on top of the key's own requests-per-minute limit. Charged like any
other SMS: it counts against the organisation's units, and it doesn't go out
while their SMS is switched off (Settings → Notifications).
"""
import logging
import re

from django.core.cache import cache
from django.db import connection
from rest_framework import serializers, status
from rest_framework.response import Response

from partner_api.authentication import client_ip
from partner_api.models import PartnerSms
from partner_api.permissions import require_scope
from partner_api.views.base import PartnerAPIView

logger = logging.getLogger("partner_api")

MAX_LENGTH = 160
# (requests, seconds) allowed per phone number per organisation.
PHONE_LIMITS = [(3, 10 * 60), (10, 24 * 60 * 60)]

# 07xx / 01xx, with 0, 254 or +254 in front.
_KE_MOBILE = re.compile(r"^(?:\+?254|0)?([17]\d{8})$")


def kenyan_mobile(raw):
    """'+2547XXXXXXXX' for a Kenyan mobile number in any usual spelling, else None."""
    m = _KE_MOBILE.match(re.sub(r"[\s\-()]", "", str(raw or "")))
    return f"+254{m.group(1)}" if m else None


class SmsSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)
    message = serializers.CharField(max_length=MAX_LENGTH, trim_whitespace=True)

    def validate_phone(self, value):
        phone = kenyan_mobile(value)
        if phone is None:
            raise serializers.ValidationError("Send a Kenyan mobile number, e.g. +254712345678 or 0712345678.")
        return phone


def _over_phone_limit(phone):
    """Count this request against the number's limits; seconds to wait if it's over one, else 0."""
    for allowed, window in PHONE_LIMITS:
        key = f"partner_sms:{connection.schema_name}:{phone}:{window}"
        cache.add(key, 0, timeout=window)
        try:
            count = cache.incr(key)
        except ValueError:          # expired between add and incr
            cache.set(key, 1, timeout=window)
            count = 1
        if count > allowed:
            return window
    return 0


class SendSmsView(PartnerAPIView):
    """POST {phone, message} → 202 {id, phone, units} once the gateway accepts it."""
    permission_classes = PartnerAPIView.permission_classes + [require_scope("sms:send")]

    def post(self, request):
        from clients.services.platform_sms import PlatformSMSLimitReached
        from integrations.exceptions import IntegrationNotConfigured
        from notifications.services.bulk_sms import sms_parts
        from notifications.services.sms_service import SMSDisabled, SMSService
        from publicaudit.services.delivery_log import redact

        serializer = SmsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone, message = serializer.validated_data["phone"], serializer.validated_data["message"]

        wait = _over_phone_limit(phone)
        if wait:
            response = Response({"detail": "Too many messages to this number. Try again later."},
                                status=status.HTTP_429_TOO_MANY_REQUESTS)
            response["Retry-After"] = str(wait)
            return response

        log = PartnerSms(api_key=request.auth, phone=phone, preview=redact(message, limit=200),
                         length=len(message), units=sms_parts(message), ip_address=client_ip(request))
        try:
            SMSService().send_raw(phone, message)
        except SMSDisabled:
            return self._refused(log, "SMS is switched off for this organisation (Settings → Notifications).",
                                 status.HTTP_409_CONFLICT)
        except PlatformSMSLimitReached:
            return self._refused(log, "This organisation has used all its SMS units.",
                                 status.HTTP_402_PAYMENT_REQUIRED)
        except IntegrationNotConfigured:
            return self._refused(log, "SMS isn't set up for this organisation.",
                                 status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception as exc:
            logger.exception("Partner SMS to %s failed", phone)
            log.status, log.error, log.units = PartnerSms.Status.FAILED, str(exc)[:255], 0
            log.save()
            return Response({"detail": "The SMS gateway didn't accept the message. Try again shortly.",
                             "id": log.pk}, status=status.HTTP_502_BAD_GATEWAY)

        log.status = PartnerSms.Status.SENT
        log.save()
        return Response({"id": log.pk, "phone": phone, "units": log.units}, status=status.HTTP_202_ACCEPTED)

    @staticmethod
    def _refused(log, detail, code):
        log.status, log.error, log.units = PartnerSms.Status.REFUSED, detail[:255], 0
        log.save()
        return Response({"detail": detail, "id": log.pk}, status=code)
