"""
ussd/views.py

Three entry points:
  1. ussd_global_view          — single AT callback URL for all tenants
                                 uses PublicMemberIndex for phone → tenant routing
                                 handles self-registration (unknown phones)

  2. ussd_session_view         — slug-based, one URL per tenant
                                 used when tenant is known from the URL

  3. ussd_intouch_session_view — slug-based, JSON wire format for Brilio's
                                 USSD gateway (Intouch VAS relay) instead of AT
"""

import hmac
import json
import logging
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_tenants.utils import schema_context

from ussd.utils.org_name import member_facing_name

from ussd.handlers.repay_loan import repay_loan_handler
from ussd import constants
from ussd.utils.registration_utils import normalize_phone
from clients.models import Client
from partner_api.authentication import client_ip

logger = logging.getLogger("ussd.views")


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT 1 — Global (single AT callback, routes via PublicMemberIndex)
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def ussd_global_view(request) -> HttpResponse:
    """
    Single Africa's Talking callback URL for all tenants.
    URL: POST /integrations/ussd/session/

    Routing logic:
      - Known phone   → look up tenant via PublicMemberIndex → dispatch
      - Unknown phone → cannot determine tenant → instruct to contact lender
    
    NOTE: Self-registration via this endpoint is not supported because we
    cannot determine which tenant the user belongs to from phone alone.
    Use the slug-based endpoint (ussd_session_view) for self-registration.
    """
    if request.method != "POST":
        return HttpResponse("Method not allowed", status=405)

    session_id = request.POST.get("sessionId", "").strip()
    raw_phone  = request.POST.get("phoneNumber", "").strip()
    text       = request.POST.get("text", "").strip()

    phone = normalize_phone(raw_phone)
    if "Invalid" in phone:
        return HttpResponse(f"END {phone}", content_type="text/plain")

    try:
        # ── 1. Resolve tenant(s) from public index (no schema_context needed) ─
        from indexing.models import PublicMemberIndex

        matches = list(
            PublicMemberIndex.objects
            .filter(phone_number=phone, is_active=True)
            .select_related("client")
            .order_by("tenant_schema")
        )

        if not matches:
            logger.info(f"[USSD Global] Unknown phone={phone} — not in index")
            return HttpResponse(
                "END Your number is not registered. "
                "Please contact your lender's administrator to register.",
                content_type="text/plain",
            )

        # ── 1b. Same phone registered in more than one tenant — the global
        # callback has no other way to know which one the caller means, so
        # the first menu level always asks. The chosen index is consumed
        # from `text` before handing the rest of the session to _dispatch,
        # so every handler downstream still sees a normal, single-tenant
        # session string starting fresh from "".
        if len(matches) > 1:
            parts = text.split("*") if text else [""]
            selector, remaining_parts = parts[0], parts[1:]

            if not selector:
                menu_lines = "\n".join(
                    f"{i}. {member_facing_name(m.client)}" for i, m in enumerate(matches, start=1)
                )
                return HttpResponse(
                    f"CON Multiple accounts found for this number:\n{menu_lines}\n"
                    f"Reply with the number of your lender",
                    content_type="text/plain",
                )

            try:
                index = matches[int(selector) - 1]
            except (ValueError, IndexError):
                return HttpResponse(
                    "END Invalid selection. Please dial again and choose a "
                    "valid option.",
                    content_type="text/plain",
                )

            text = "*".join(remaining_parts)
        else:
            index = matches[0]

        client      = index.client
        schema_slug = index.tenant_schema

        logger.info(
            f"[USSD Global] Routed phone={phone} → schema={schema_slug} "
            f"session={session_id}"
        )

        # ── 2. Enter tenant schema and dispatch ────────────────────────
        _note_ussd_activity(client, schema_slug, phone)
        _check_tenant_suspended(client, schema_slug)
        with schema_context(schema_slug):
            _check_ussd_enabled(client, schema_slug)
            return _dispatch(request, session_id, phone, text, client, schema_slug)

    except _USSDDisabled as e:
        return HttpResponse(str(e), content_type="text/plain")

    except Exception:
        logger.exception(
            f"[USSD Global] Fatal error — phone={phone} session={session_id}"
        )
        return HttpResponse(
            "END System error. Please try again later.",
            content_type="text/plain",
        )


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT 2 — Slug-based (one URL per tenant, supports self-registration)
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def ussd_session_view(request, schema_slug: str) -> HttpResponse:
    """
    Slug-based USSD entry point — one URL per tenant.
    URL: POST /integrations/ussd/session/{schema_slug}/

    Supports self-registration because the tenant is known from the URL.
    Africa's Talking is configured with this URL per tenant.
    """
    if request.method != "POST":
        return HttpResponse("Method not allowed", status=405)

    session_id = request.POST.get("sessionId", "").strip()
    raw_phone  = request.POST.get("phoneNumber", "").strip()
    text       = request.POST.get("text", "").strip()

    phone = normalize_phone(raw_phone)
    if "Invalid" in phone:
        return HttpResponse(f"END {phone}", content_type="text/plain")

    try:
        # ── 1. Resolve tenant from slug (Client lives in public schema) ─
        try:
            client = Client.objects.get(schema_name=schema_slug)
        except Client.DoesNotExist:
            logger.warning(f"[USSD] Unknown schema_slug={schema_slug}")
            return HttpResponse("END Service not found.", content_type="text/plain")

        logger.info(
            f"[USSD Slug] schema={schema_slug} phone={phone} session={session_id}"
        )

        # ── 2. Enter tenant schema and dispatch ────────────────────────
        _note_ussd_activity(client, schema_slug, phone)
        _check_tenant_suspended(client, schema_slug)
        with schema_context(schema_slug):
            _check_ussd_enabled(client, schema_slug, request)
            return _dispatch(request, session_id, phone, text, client, schema_slug)

    except _USSDDisabled as e:
        return HttpResponse(str(e), content_type="text/plain")

    except Exception:
        logger.exception(
            f"[USSD Slug] Fatal error — slug={schema_slug} session={session_id}"
        )
        return HttpResponse(
            "END System error. Please try again later.",
            content_type="text/plain",
        )


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT 3 — JSON gateways: Brilio (Intouch VAS relay) and others
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def ussd_intouch_session_view(request, schema_slug: str) -> JsonResponse:
    """
    POST /integrations/ussd/intouch/session/<schema_slug>/   (Brilio Technologies)
    POST /integrations/ussd/gateway/session/<schema_slug>/   (any other gateway)

    Both paths share this contract; the second just gives non-Brilio
    gateways a provider-neutral URL.

    Same per-tenant dispatch as ussd_session_view, wired for Brilio's USSD
    gateway (which itself relays Intouch VAS) instead of Africa's Talking:
    JSON body + `Authentication`-header auth in, {text, responseType} JSON
    out — rather than AT's form-encoded body and plain "CON "/"END " text.
    Deliberately skips _check_ussd_enabled() (that gate means "has AT
    credentials configured", which doesn't apply here) — Brilio only ever
    relays a request for this schema_slug once its own UssdMenu record for
    this tenant is ACTIVE, so enablement is already gated on Brilio's side.

    The expected `Authentication` value is the tenant's own callback secret
    (USSDProviderConfig with provider brilio/other) — Brilio issues one per
    code, so each tenant has its own — or its optional sandbox secret. If the config lists allowed_ips, the
    caller must also come from one of them. settings.INTOUCH_USSD_CALLBACK_SECRET
    is only a fallback for tenants set up before the secret moved onto the config.
    """
    if request.method != "POST":
        return HttpResponse("Method not allowed", status=405)

    unauthorized = JsonResponse({"text": "Service unavailable.", "responseType": "END"}, status=401)
    auth_header = request.headers.get("Authentication", "")

    try:
        client = Client.objects.get(schema_name=schema_slug)
    except Client.DoesNotExist:
        logger.warning(f"[USSD Intouch] Unknown schema_slug={schema_slug}")
        return unauthorized

    with schema_context(schema_slug):
        expected, disabled, config = _intouch_expected_secrets(client)
    if not auth_header or not any(hmac.compare_digest(auth_header, s) for s in expected):
        logger.warning(f"[USSD Intouch] Invalid/missing Authentication header — schema={schema_slug}")
        return unauthorized
    ip = client_ip(request)
    if config is not None and not config.ip_allowed(ip):
        logger.warning(f"[USSD Intouch] Caller {ip} not in allowed IPs — schema={schema_slug}")
        return unauthorized
    if disabled:
        logger.warning(f"[USSD Intouch] USSD switched off for schema={schema_slug}")
        return JsonResponse({"text": "USSD service is not available for this organization.", "responseType": "END"})

    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        logger.warning(f"[USSD Intouch] Malformed JSON body — schema={schema_slug}")
        return JsonResponse({"text": "Service unavailable.", "responseType": "END"}, status=400)

    session_id = str(payload.get("sessionId", "")).strip()
    text       = str(payload.get("text", "")).strip()
    raw_phone  = str(payload.get("msisdn", "")).strip()

    phone = normalize_phone(raw_phone)
    if "Invalid" in phone:
        return JsonResponse({"text": phone, "responseType": "END"})

    try:
        logger.info(
            f"[USSD Intouch] schema={schema_slug} phone={phone} session={session_id}"
        )

        _note_ussd_activity(client, schema_slug, phone)
        _check_tenant_suspended(client, schema_slug)
        with schema_context(schema_slug):
            return _to_intouch_response(_dispatch(request, session_id, phone, text, client, schema_slug))

    except _USSDDisabled as e:
        return _to_intouch_response(HttpResponse(str(e), content_type="text/plain"))

    except Exception:
        logger.exception(
            f"[USSD Intouch] Fatal error — schema={schema_slug} session={session_id}"
        )
        return JsonResponse({"text": "System error. Please try again later.", "responseType": "END"})


def _intouch_expected_secrets(client: Client):
    """
    (secrets, disabled, config) for a JSON-gateway request. Must be called
    inside schema_context. The tenant's Brilio/other config wins — its live
    callback secret plus the optional sandbox one, so Brilio's developer-portal
    sandbox code and the live menu both work against the same URL. With no
    config, falls back to the platform-wide env secret (legacy setup, never
    "disabled", no IP allowlist).
    """
    from integrations.models.ussd_configs import USSDProviderConfig

    config = USSDProviderConfig.objects.filter(
        tenant=client, provider__in=USSDProviderConfig.SECRET_PROVIDERS,
    ).first()
    if config and config.accepted_secrets():
        return config.accepted_secrets(), not config.is_active, config
    legacy = settings.INTOUCH_USSD_CALLBACK_SECRET
    return ([legacy] if legacy else []), False, None


def _to_intouch_response(http_response: HttpResponse) -> JsonResponse:
    """Translates a handler's AT-style 'CON <text>' / 'END <text>' plain-text body into Intouch's {text, responseType} JSON shape."""
    body = http_response.content.decode("utf-8").strip()
    response_type, _, text = body.partition(" ")
    if response_type not in ("CON", "END"):
        response_type, text = "END", body
    return JsonResponse({"text": text, "responseType": response_type})


# ─────────────────────────────────────────────────────────────────────────────
# INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────────────────────

class _USSDDisabled(Exception):
    """Raised when USSD is not configured or disabled for a tenant."""
    pass


def _note_ussd_activity(client: Client, schema_slug: str, phone: str) -> None:
    """Admin portal "Last seen": a client dialled in (blocked if suspended)."""
    from clients.services.activity_tracker import record_activity, CLIENT, USSD

    blocked = not client.is_active or client.status == Client.Status.SUSPENDED
    record_activity(schema_slug, actor=CLIENT, channel=USSD, user=phone, blocked=blocked)


def _check_tenant_suspended(client: Client, schema_slug: str) -> None:
    """
    Blocks USSD access for a suspended/inactive tenant. `/integrations/` is
    a public path in APITenantMiddleware (USSD gateways can't send an
    X-Tenant header), so unlike the rest of the API, suspension is never
    enforced upstream for this endpoint — it must be checked here.
    Mirrors the condition in APITenantMiddleware._suspension_response().
    """
    if client.is_active and client.status != Client.Status.SUSPENDED:
        return
    logger.warning(f"[USSD] Blocked — tenant suspended/inactive: {schema_slug}")
    raise _USSDDisabled("END Service unavailable. Please contact your lender.")


def _check_ussd_enabled(client: Client, schema_slug: str, request=None) -> None:
    """
    Verifies USSD is active for this tenant and, when the config lists
    allowed_ips, that the caller is one of them.
    Must be called from inside schema_context(schema_slug).
    Raises _USSDDisabled if not configured, inactive, or the IP isn't allowed.
    """
    from integrations.models.ussd_configs import USSDProviderConfig

    try:
        config = USSDProviderConfig.objects.get(tenant=client, is_active=True)
    except USSDProviderConfig.DoesNotExist:
        logger.warning(f"[USSD] Service disabled or not configured for: {schema_slug}")
        raise _USSDDisabled(
            "END USSD service is not available for this organization."
        )
    if request is not None:
        ip = client_ip(request)
        if not config.ip_allowed(ip):
            logger.warning(f"[USSD] Caller {ip} not in allowed IPs — schema={schema_slug}")
            raise _USSDDisabled("END Service unavailable.")


def _dispatch(request, session_id: str, phone: str, text: str, client, schema_slug: str) -> HttpResponse:
    """
    Routes an authenticated USSD session to the correct handler.

    IMPORTANT: Always called from inside schema_context(schema_slug).

    Routing order (sequence matters):
      1. No member        → self-registration
      2. No PIN           → force PIN setup   (admin-created members)
      3. Not activated    → block with message
      4. PIN locked       → block with message
      5. USSD disabled    → block with message
      6. Main menu / handlers
    """
    from members.models.member import Member
    from ussd.handlers.registration import handle_registration
    from ussd.handlers.apply_loan import apply_loan_handler
    from ussd.handlers.mini_statement import MiniStatementHandler
    from ussd.handlers.check_limit import check_limit_handler
    from ussd.handlers.set_pin import set_pin_handler

    parts = text.split("*")

    member = (
        Member.objects
        .filter(tenant_user__phone_number=phone)
        .select_related("tenant_user")
        .first()
    )

    # ── 1. Unknown phone → self-registration ──────────────────────────
    # Only reachable via slug-based endpoint (tenant is known from URL).
    # Global endpoint never reaches here — unknown phones are rejected above.
    if not member:
        logger.info(f"[USSD] New user phone={phone} schema={schema_slug} → registration")
        return handle_registration(request, session_id, phone, text, client=client)

    # ── 2. Member exists but no PIN → force PIN setup ─────────────────
    # Admin-created members land here on first dial.
    # Must come BEFORE activation check — PIN setup precedes activation.
    if not member.tenant_user.has_pin:
        logger.info(
            f"[USSD] No PIN set — member_id={member.id} → set_pin_handler"
        )
        return set_pin_handler(request, session_id, phone, text, member)

    # ── 3. Not yet activated ───────────────────────────────────────────
    if not member.is_activated:
        return HttpResponse(
            "END Your account is pending activation. "
            "Please contact your administrator.",
            content_type="text/plain",
        )

    # ── 4. PIN locked ──────────────────────────────────────────────────
    if member.tenant_user.is_pin_locked():
        return HttpResponse(
            "END Your PIN is locked due to multiple failed attempts. "
            "Please contact support.",
            content_type="text/plain",
        )

    # ── 5. USSD channel disabled on member's profile ──────────────────
    if not member.can_use_ussd():
        return HttpResponse(
            "END USSD access is disabled for your account. "
            "Please contact your administrator.",
            content_type="text/plain",
        )

    # ── 6. Main menu ───────────────────────────────────────────────────
    if text == "":
        return HttpResponse(
            f"CON Welcome back to {member_facing_name(client)}!\n"
            "1. Apply Loan\n"
            "2. Repay Loan\n"
            "3. Check Limit\n"
            "4. Mini Statement\n"
            "5. Exit",
            content_type="text/plain",
        )

    # ── 7. Route by menu choice ────────────────────────────────────────
    choice = parts[0]

    if choice == "1":
        return apply_loan_handler(request, session_id, phone, text, member=member)

    if choice == "2":
        return repay_loan_handler(request, session_id, phone, text, member=member)

    if choice == "3":
        return check_limit_handler(request, session_id, phone, text, member=member)

    if choice == "4":
        return MiniStatementHandler(
            request, session_id, phone, text, member=member
        ).handle()

    if choice == "5":
        return HttpResponse(constants.EXIT_MESSAGE, content_type="text/plain")

    return HttpResponse(constants.INVALID_OPTION, content_type="text/plain")