"""
Phone CALL for serious security alerts, on top of the SMS — attacks tend to
happen overnight and an SMS doesn't wake anyone (asked for 2026-12-04, after
the 2026-11-19 and 2026-12-03 fake-signup attacks).

Provider: Africa's Talking Voice. Set in backend/env/.env.prod:
    AT_USERNAME                    Africa's Talking app username
    AT_API_KEY                     its API key
    AT_VOICE_NUMBER                the AT voice number calls come from, e.g. +254711082xxx
    SECURITY_CALL_PHONE            who gets called (default +254799043853)
    SECURITY_CALL_CALLBACK_SECRET  random string; also goes in the callback URL below
and in the AT dashboard set the voice number's callback URL to:
    https://www.lendpoint.africa/integrations/security-call/<SECURITY_CALL_CALLBACK_SECRET>/

When the call is answered AT asks that URL what to do; it answers with a short
spoken message (read twice). Nothing sensitive is spoken — just what happened
and "check your SMS"; the details are in the SMS and the admin Support desk.

Without the AT settings this does nothing (the SMS still goes out). At most
one call per CALL_COOLDOWN_SECONDS, so a night-long attack can't ring nonstop.
"""
import logging
import os
from xml.sax.saxutils import escape

import requests
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseNotFound
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger("security.alerts")

AT_VOICE_URL = "https://voice.africastalking.com/call"
CALL_COOLDOWN_SECONDS = 20 * 60
_MESSAGE_KEY = "security_call:message"


def _env(name, default=""):
    return (os.getenv(name) or default).strip()


def call_configured() -> bool:
    return bool(_env("AT_USERNAME") and _env("AT_API_KEY") and _env("AT_VOICE_NUMBER"))


def place_call(spoken: str) -> bool:
    """Ring the operator. Returns True if Africa's Talking queued the call.
    Never raises — alerting must not break whatever triggered it."""
    if not call_configured():
        return False
    if not cache.add("security_call:cooldown", 1, timeout=CALL_COOLDOWN_SECONDS):
        logger.info("[SecurityCall] Skipped (a call was placed in the last %ss): %s",
                    CALL_COOLDOWN_SECONDS, spoken)
        return False
    # What the callback will say once the call is answered.
    cache.set(_MESSAGE_KEY, spoken[:300], timeout=3600)
    try:
        res = requests.post(
            AT_VOICE_URL,
            headers={"apiKey": _env("AT_API_KEY"), "Accept": "application/json"},
            data={
                "username": _env("AT_USERNAME"),
                "from": _env("AT_VOICE_NUMBER"),
                "to": _env("SECURITY_CALL_PHONE", "+254799043853"),
            },
            timeout=10,
        )
        body = res.json() if res.content else {}
        entries = body.get("entries") or []
        queued = res.ok and any((e.get("status") or "").lower() == "queued" for e in entries)
        if queued:
            logger.warning("[SecurityCall] Calling operator: %s", spoken)
        else:
            logger.error("[SecurityCall] AT did not queue the call: %s %s", res.status_code, body)
            cache.delete("security_call:cooldown")
        return queued
    except Exception:
        logger.exception("[SecurityCall] Call failed")
        cache.delete("security_call:cooldown")
        return False


def _voice_xml(text: str) -> str:
    said = escape(text)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Say>{said}</Say>"
        "<Say>Again.</Say>"
        f"<Say>{said}</Say>"
        "</Response>"
    )


@csrf_exempt
@require_POST
def security_call_callback(request, secret):
    """Africa's Talking voice callback: what to say when the call is answered."""
    expected = _env("SECURITY_CALL_CALLBACK_SECRET")
    if not expected or not constant_time_compare(secret, expected):
        return HttpResponseNotFound()
    # AT also posts here when the call ends (isActive=0) — nothing to say then.
    if request.POST.get("isActive", "1") == "0":
        return HttpResponse("", content_type="application/xml")
    message = cache.get(_MESSAGE_KEY) or f"{settings.PLATFORM_NAME} security alert. Please check your SMS."
    return HttpResponse(_voice_xml(message), content_type="application/xml")
