import re
import requests
import logging
from types import SimpleNamespace

from django.conf import settings
from django.db import connection
from django_tenants.utils import get_public_schema_name

from integrations.exceptions import IntegrationNotConfigured


class SMSDisabled(Exception):
    """The organisation has SMS switched off; only essential SMS (sign-in codes, passwords) go out."""

logger = logging.getLogger('notifications.sms_service')


class SMSService:
    """
    Multi-tenant SMS service.

    Credentials are read from the tenant's own SMSConfig (api_endpoint,
    api_key, sender_id, username) if one exists — a tenant that has added
    their own gateway in the SMS integrations form always sends through
    their own account.

    If a tenant has NOT configured their own SMSConfig, sends fall back to
    the platform account (SMS_API_* env vars, provider set via
    SMS_PROVIDER_NAME) so the feature still works out of the box / for
    testing. The moment a tenant saves their own SMSConfig row, that row
    takes over — no code change or flag flip required.

    Provider dispatch is based on SMSConfig.provider_name:
      - "mobitech" (default / unrecognised)  → Mobitech JSON API
      - "africastalking" / "africa's talking" → Africa's Talking API
      - "brilio" / "briliotech" / "brilio technologies" → Briliotech reseller
        gateway (Authorization: Bearer, its own msisdn/sender_id/sms_type
        body shape) — this is the correct path for a client-issued
        Briliotech bulk-portal API key, e.g. a tenant sending under the
        BRILIOTECH sender ID.
      - "intouchvas" (Intouch VAS DIRECT — only ever valid for Briliotech's
        own platform-level master key; a client-issued Briliotech key will
        always be rejected here, since Intouch only recognises the one
        master credential Briliotech holds) → Intouch VAS transactional API
      - Any other value uses the Mobitech format (most generic Kenyan providers accept it)

    Supported phone input formats (E.164, using the tenant's configured
    dial code — see LocalizationSettings.phone_country_code, defaults to
    Uganda +256 when no tenant context is available):
        0772123456, 256772123456, +256772123456, 772123456
    """

    # ── Phone normalisation ────────────────────────────────────────────────────

    def _get_dial_code(self) -> str:
        """
        Tenant's configured E.164 dial code (digits only, no '+'), e.g. "254"
        for Kenya or "256" for Uganda. Falls back to Uganda when running in
        the public schema (LocalizationSettings is a tenant-app model) or
        when the tenant hasn't configured one.
        """
        if connection.schema_name != get_public_schema_name():
            try:
                from settings.models.localization_settings import LocalizationSettings
                loc = LocalizationSettings.objects.first()
                if loc and loc.phone_country_code:
                    return loc.phone_country_code.lstrip("+")
            except Exception:
                pass
        return "256"

    def normalize_phone(self, phone: str) -> str:
        if not phone:
            raise ValueError("Phone number is None or empty")
        phone = re.sub(r"[\s\-\(\)]", "", str(phone))
        explicit_international = phone.startswith("+")
        phone = phone.lstrip("+")

        dial_code = self._get_dial_code()
        # Digits after the dial code: 9 for most countries; Nigeria 10, Botswana 8…
        from settings.models.localization_settings import phone_lengths
        lengths = phone_lengths(dial_code)

        for n in lengths:
            if re.match(rf"^{dial_code}\d{{{n}}}$", phone):
                return "+" + phone
            if re.match(rf"^0\d{{{n}}}$", phone):
                return "+" + dial_code + phone[1:]
            if re.match(rf"^[1-9]\d{{{n - 1}}}$", phone):
                return "+" + dial_code + phone

        # "+256770646521" is unambiguous E.164 whatever this schema's country
        # is. Without this, platform-level sends (public schema → Kenya) to a
        # Ugandan client's stored +256 number failed with "Unrecognized format".
        if explicit_international and re.match(r"^[1-9]\d{9,14}$", phone):
            return "+" + phone

        local = "X" * lengths[-1]
        raise ValueError(
            f"Unrecognized phone number format: '{phone}' for dial code "
            f"+{dial_code}. Expected: 0{local}, {dial_code}{local}, "
            f"+{dial_code}{local}, or {local}"
        )

    # ── Tenant config lookup ───────────────────────────────────────────────────

    def _get_system_config(self):
        """
        Platform-level fallback, sourced from env vars. Used only when the
        tenant has no SMSConfig of their own.
        """
        api_endpoint = getattr(settings, "SMS_API_URL", None)
        api_key      = getattr(settings, "SMS_API_KEY", None)
        username     = getattr(settings, "SMS_API_USERNAME", None)
        sender_id    = getattr(settings, "SMS_SENDER_NAME", None)
        # base.py always defines SMS_PROVIDER_NAME (env var or its own
        # "intouchvas" default), so this getattr fallback never actually
        # triggers — kept in sync with base.py's default rather than the
        # stale "mobitech" that used to live here, to avoid misleading
        # whoever reads this next into thinking Mobitech is the fallback.
        provider     = getattr(settings, "SMS_PROVIDER_NAME", "intouchvas")

        if not (api_endpoint and api_key and sender_id):
            return None

        return SimpleNamespace(
            provider_name=provider,
            api_endpoint=api_endpoint,
            api_key=api_key,
            username=username,
            sender_id=sender_id,
        )

    # ── Provider dispatch ──────────────────────────────────────────────────────

    def _send_via_mobitech(self, normalized_phone: str, message: str,
                           endpoint: str, api_key: str, sender_id: str,
                           username: str = None) -> dict:
        """
        Mobitech Technologies API (and any compatible provider).
        Auth:    h_api_key header (+ username, required by Mobitech to resolve
                 which sub-account the api_key belongs to — omitting it causes
                 a [1006] Invalid credentials error on non-master accounts).
        Success: response list item with status_code == "1000"
        """
        payload = {
            "mobile": normalized_phone,
            "message": message,
            "sender_name": sender_id,
            "service_id": 0,
            "response_type": "json",
        }
        if username:
            payload["username"] = username
        headers = {
            "Content-Type": "application/json",
            "h_api_key": api_key,
        }

        resp = requests.post(endpoint, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        item = data[0] if isinstance(data, list) else data
        code = str(item.get("status_code", ""))
        desc = item.get("status_desc", "Unknown")

        if code != "1000":
            raise RuntimeError(
                f"Mobitech API error for {normalized_phone}: [{code}] {desc}"
            )

        logger.info(
            "[SMS] Mobitech delivered | phone=%s | msg_id=%s | cost=%s | balance=%s",
            normalized_phone,
            item.get("message_id"),
            item.get("message_cost"),
            item.get("credit_balance"),
        )
        return data

    def _send_via_intouchvas(self, normalized_phone: str, message: str,
                              endpoint: str, api_key: str, sender_id: str) -> dict:
        """
        Intouch VAS transactional SMS API (used for the platform's own
        BRILIOTECH sender ID).
        Auth:    x-api-key header
        msisdn:  digits only, no leading '+' (e.g. 254712345678)
        Success: response JSON includes a non-empty transaction_id — Intouch
                 overloads HTTP status codes for unrelated failure reasons,
                 so transaction_id is the only reliable success signal.
        """
        payload = {
            "message": message,
            "msisdn": normalized_phone.lstrip("+"),
            "sender_id": sender_id,
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
        }

        resp = requests.post(endpoint, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            data = {"message": str(data)}

        if not data.get("transaction_id"):
            # data.get("message") is frequently absent too, which previously
            # collapsed every distinct failure (bad key, no balance, sender_id
            # not approved, ...) into the same unhelpful "Unknown error" —
            # log the raw body so the real cause is visible in Celery logs.
            logger.error(
                "[SMS] Intouch VAS rejected send | phone=%s | http_status=%s | body=%s",
                normalized_phone, resp.status_code, data,
            )
            raise RuntimeError(
                f"Intouch VAS API error for {normalized_phone}: {data.get('message', 'Unknown error')}"
            )

        logger.info(
            "[SMS] Intouch VAS accepted (no delivery receipt) | phone=%s | transaction_id=%s",
            normalized_phone, data.get("transaction_id"),
        )
        return data

    def _send_via_briliotech(self, normalized_phone: str, message: str,
                              endpoint: str, api_key: str, sender_id: str) -> dict:
        """
        Briliotech reseller gateway — a white-labeled proxy in front of
        Intouch VAS. A client-issued Briliotech bulk-portal key authenticates
        against Briliotech's own account, which then forwards to Intouch VAS
        using Briliotech's own separate master credential — the client's key
        never touches Intouch directly.

        Auth:    Authorization: Bearer <key> — Briliotech's own
                 ApiKeyAuthentication only reads the standard Authorization
                 header; sending the key under any other header name (e.g.
                 x-api-key or h_api_key) is silently treated as
                 unauthenticated and rejected before the message body is
                 ever inspected.
        Body:    recipients (a list, even for a single number)/message/
                 sender_id (+ sms_type/send_path) — confirmed live 2026-08-23:
                 Briliotech's direct-send path reads data["recipients"], not
                 a singular "msisdn" field like Intouch VAS's own raw API —
                 sending "msisdn" instead gets 400 "At least one recipient is
                 required for a direct send."
        Success: HTTP 201 with a transaction_id (and batch_id) in the body.
        Errors:  real HTTP status codes with a `detail` message — 402
                 (insufficient wallet balance), 403 (sender ID not approved
                 for this organization), 429 (rate limited), 502 (upstream/
                 Intouch failure) — unlike Mobitech/Intouch VAS, which
                 overload 200-ish responses with an in-body status code.
        """
        payload = {
            "message": message,
            "recipients": [normalized_phone.lstrip("+")],
            "sender_id": sender_id,
            "sms_type": "transactional",
            "send_path": "direct",
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        resp = requests.post(endpoint, json=payload, headers=headers, timeout=10)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {"detail": str(data)}

        if resp.status_code >= 300 or not data.get("transaction_id"):
            detail = data.get("detail") or data.get("message") or f"HTTP {resp.status_code}"
            raise RuntimeError(f"Briliotech API error for {normalized_phone}: {detail}")

        logger.info(
            "[SMS] Briliotech delivered | phone=%s | transaction_id=%s | batch_id=%s",
            normalized_phone, data.get("transaction_id"), data.get("batch_id"),
        )
        return data

    def _send_via_africastalking(self, normalized_phone: str, message: str,
                                  endpoint: str, api_key: str, sender_id: str,
                                  username: str) -> dict:
        """
        Africa's Talking SMS API.
        Auth:    apiKey header
        Format:  application/x-www-form-urlencoded
        """
        payload = {
            "username": username,
            "to": normalized_phone,
            "message": message,
            "from": sender_id,
        }
        headers = {
            "apiKey": api_key,
            "Accept": "application/json",
        }

        resp = requests.post(endpoint, data=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        # AT returns {"SMSMessageData": {"Recipients": [{"statusCode": 101, ...}]}}
        recipients = (
            data.get("SMSMessageData", {}).get("Recipients", [])
        )
        if not recipients:
            raise RuntimeError(
                f"Africa's Talking: no recipients in response for {normalized_phone}"
            )
        status_code = recipients[0].get("statusCode")
        if status_code != 101:
            raise RuntimeError(
                f"Africa's Talking error for {normalized_phone}: statusCode={status_code}"
            )

        logger.info(
            "[SMS] Africa's Talking delivered | phone=%s | messageId=%s | cost=%s",
            normalized_phone,
            recipients[0].get("messageId"),
            recipients[0].get("cost"),
        )
        return data

    # ── Public entry point ─────────────────────────────────────────────────────

    def send_raw(self, phone_number: str, message: str, essential: bool = False,
                 _system_only: bool = False) -> dict | None:
        """
        Send an SMS using the current tenant's own SMSConfig if they've added
        one, otherwise the platform's fallback config (see
        _get_system_config). Raises IntegrationNotConfigured only if neither
        is available.

        On the platform account a tenant's SMS count against its allowance
        (clients.services.platform_sms) and raise PlatformSMSLimitReached
        once it's used up. essential=True (sign-in codes, OTPs, staff
        passwords) always sends, but still counts.
        """
        try:
            normalized = self.normalize_phone(phone_number)
        except ValueError as exc:
            logger.error("[SMS] Phone normalisation failed | raw=%s | error=%s", phone_number, exc)
            raise

        if not message or not message.strip():
            logger.error("[SMS] Message is empty | phone=%s", normalized)
            raise ValueError("SMS message body is empty")

        # The organisation's SMS master switch (Settings → Notifications) is off:
        # nothing but sign-in codes and passwords goes out — that covers the
        # senders that don't go through the notification dispatcher (bulk SMS,
        # collection-sheet reminders) as well.
        if not essential and connection.schema_name != get_public_schema_name():
            from settings.models.notification_prefferences import NotificationPreferences
            prefs = NotificationPreferences.objects.first()
            if prefs is not None and not prefs.sms_enabled:
                logger.info("[SMS] Not sent — SMS switched off for this organisation | phone=%s", normalized)
                raise SMSDisabled("SMS is switched off for this organisation (Settings → Notifications).")

        # `integrations` (and its SMSConfig table) is a TENANT_APPS app — its
        # table isn't on the public schema's search_path, so looking it up
        # while running in the public schema (e.g. Client-level system
        # notifications like trial/billing reminders) would raise
        # ProgrammingError. Go straight to the platform fallback there.
        tenant_config = None
        if connection.schema_name != get_public_schema_name() and not _system_only:
            from integrations.models.sms_configs import SMSConfig
            from clients.services.platform_sms import billed_monthly
            tenant_config = SMSConfig.objects.first()
            if tenant_config is not None and billed_monthly():
                tenant_config = None
        config = tenant_config or self._get_system_config()
        if not config:
            logger.error("[SMS] No tenant SMSConfig and no system fallback configured | phone=%s", normalized)
            raise IntegrationNotConfigured("SMS")

        own_sender = ""
        if tenant_config is None and connection.schema_name != get_public_schema_name() and not _system_only:
            from clients.services.platform_sms import current_sender_id
            own_sender = current_sender_id()
            config.sender_id = own_sender or config.sender_id

        # Defensive strip: a stray trailing space/newline pasted into the
        # integrations form (pre-dating server-side trimming) silently
        # breaks gateway auth with no useful error from the provider.
        endpoint  = (config.api_endpoint or "").strip()
        api_key   = (config.api_key or "").strip()
        sender_id = (config.sender_id or "").strip()
        username  = (config.username or "").strip()
        provider  = (config.provider_name or "").strip().lower().replace("'", "").replace(" ", "")
        logger.info(
            "[SMS] Using %s config | provider=%s | sender=%s | phone=%s",
            "tenant" if tenant_config else "SYSTEM FALLBACK",
            config.provider_name, sender_id, normalized,
        )

        logger.info(
            "[SMS] Sending | phone=%s (raw: %s) | length=%d | provider=%s",
            normalized, phone_number, len(message), provider,
        )

        # Tenant on LendPoint's own SMS account → count it against their cap.
        from publicaudit.services import delivery_log
        log = dict(channel="sms", recipient=normalized, body=message,
                   provider=config.provider_name or provider, sender=sender_id)

        reservation = None
        if tenant_config is None and connection.schema_name != get_public_schema_name():
            from clients.services import platform_sms
            from notifications.services.bulk_sms import sms_parts
            try:
                reservation = platform_sms.consume(sms_parts(message), essential=essential)
            except Exception as exc:
                delivery_log.record(status="failed", error=f"Not sent — {exc}", **log)
                raise
        try:
            response = self._dispatch(provider, normalized, message, endpoint, api_key, sender_id, username)
            delivery_log.record(status="accepted", response=response, **log)
            return response
        except Exception as exc:
            delivery_log.record(status="failed", error=exc, **log)
            # The gateway rejected it, so it cost nothing — give the units back.
            # Not on a timeout: the message may well have gone out.
            if reservation and not isinstance(exc, requests.exceptions.Timeout):
                from clients.services import platform_sms
                platform_sms.refund(reservation)
            # A sign-in code or password must not be lost to the organisation's own
            # gateway (empty wallet, unapproved sender, wrong key): send it once
            # through LendPoint's platform sender instead — likewise when their
            # sender ID on our account is refused. Not on a timeout — it may
            # already have been delivered.
            if (essential and (tenant_config is not None or own_sender) and not _system_only
                    and not isinstance(exc, requests.exceptions.Timeout)):
                logger.warning("[SMS] Tenant gateway or sender ID failed for an essential SMS (%s) — retrying via "
                               "the platform sender | phone=%s", exc, normalized)
                return self.send_raw(phone_number, message, essential=True, _system_only=True)
            raise

    def _dispatch(self, provider, normalized, message, endpoint, api_key, sender_id, username):
        try:
            if "brilio" in provider:
                return self._send_via_briliotech(
                    normalized, message, endpoint, api_key, sender_id
                )
            elif "intouch" in provider:
                return self._send_via_intouchvas(
                    normalized, message, endpoint, api_key, sender_id
                )
            elif "africastalking" in provider or provider == "africasatalking":
                return self._send_via_africastalking(
                    normalized, message, endpoint, api_key, sender_id, username
                )
            else:
                # Default: Mobitech format (used by Mobitech, Robsearch-compatible, and others)
                return self._send_via_mobitech(
                    normalized, message, endpoint, api_key, sender_id, username
                )

        except requests.exceptions.Timeout:
            logger.error("[SMS] Request timed out | phone=%s | provider=%s", normalized, provider)
            raise
        except requests.exceptions.HTTPError as exc:
            logger.error(
                "[SMS] HTTP error | phone=%s | status=%s | body=%s",
                normalized, exc.response.status_code if exc.response else "?",
                exc.response.text if exc.response else "",
            )
            raise
        except requests.exceptions.RequestException as exc:
            logger.error("[SMS] Request failed | phone=%s | error=%s", normalized, exc)
            raise
