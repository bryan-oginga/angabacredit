import logging

from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status

from clients.models import Client
from lendpoint.common.security_alerts import SecurityAlertService
from publicaudit.utils import get_client_ip

logger = logging.getLogger(__name__)

# Same honeypot convention as accounts/api/serializers/login.py's
# HONEYPOT_FIELD — deliberately not email/confirm/password-shaped so
# browser autofill heuristics never target it. Real users never see or
# fill it (frontend renders it off-screen, outside the <form>, with no
# label and autocomplete/tabindex disabled); any non-empty value means
# whatever submitted the form filled every input blindly, which no real
# signer-upper does.
HONEYPOT_FIELD = "hp_website"


class PublicSignupView(APIView):
    """
    POST /api/v1/onboarding/signup/

    Self-serve trial registration. No auth required.
    Creates the Client (status=PENDING), which triggers provisioning via the
    Client post_save signal, and relies on the create_business_admin task to
    send a welcome email with a temporary password once the workspace is
    ready. No email verification step — this endpoint now provisions
    unconditionally on any well-formed request, so it leans on these abuse
    defenses instead (lendpoint.common.abuse_guard, after 2026-12-03):
      - throttle_scope="signup" (per IP) and the honeypot field;
      - browsers only — curl/scripts are refused;
      - the email must be able to receive mail: no disposable, reserved
        (example.com, .test) or MX-less domains;
      - trials created per /24 per day and platform-wide per hour are capped;
      - 3 refusals from one IP in an hour bans that IP platform-wide.

    Body:
        org_name      — organization name (required)
        first_name    — owner first name (required)
        last_name     — owner last name (required)
        email         — owner email (required, unique)
        phone         — phone number (required, unique)
        country       — ISO code of the owner's country, e.g. "UG" (optional;
                        a currency code like "UGX" also works). Local-format
                        phones (07…) are read in that country, and the
                        workspace starts on its currency, timezone and phone
                        format. Without it the phone's dial code decides,
                        else Kenya.
        plan_slug     — the plan they clicked; the trial runs on Professional
                        either way, except "enterprise"
        subdomain     — preferred subdomain (optional — auto-generated if omitted)
        ref           — referrer's Client.referral_code (optional)
    """

    permission_classes = [AllowAny]
    throttle_scope = "signup"

    def get_throttles(self):
        # The scoped "signup" rate is for submissions; opening the page
        # (fetching a form token) only counts against the general anon rate.
        from rest_framework.throttling import ScopedRateThrottle
        throttles = super().get_throttles()
        if self.request.method != "POST":
            throttles = [t for t in throttles if not isinstance(t, ScopedRateThrottle)]
        return throttles

    def get(self, request):
        """The signup page calls this when it opens: a single-use form token
        the submission must carry (abuse_guard.issue_form_token)."""
        from lendpoint.common.abuse_guard import issue_form_token
        return Response({"form_token": issue_form_token("signup")})

    def post(self, request):
        from lendpoint.common.abuse_guard import (
            EMAIL_REJECTED_MESSAGE, FORM_EXPIRED_MESSAGE, consume_form_token, email_problem,
            form_token_problem, note_rejection, record_signup, scripted_client, signup_quota_reached,
            signup_suspicion,
        )
        data = request.data
        ip = get_client_ip(request)

        if scripted_client(request):
            logger.warning(
                f"[Signup] Refused scripted client IP={ip} "
                f"UA={request.META.get('HTTP_USER_AGENT', '')[:120]!r} email={data.get('email')!r}"
            )
            note_rejection(ip, "scripted_client", "signup")
            return Response(
                {"error": "Please sign up from the website at lendpoint.africa."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        honeypot_value = data.get(HONEYPOT_FIELD)
        if honeypot_value:
            note_rejection(ip, "honeypot", "signup")
            logger.warning(
                f"[Signup] Honeypot triggered — IP={ip} value={str(honeypot_value)[:200]!r}"
            )
            SecurityAlertService.alert(
                "Signup honeypot triggered",
                f"Hidden form field was filled in on the public signup form — "
                f"almost certainly a bot. IP={ip} attempted_email={data.get('email')}",
                key=ip or "unknown",
            )
            # Pretend success so the bot doesn't learn it was caught and
            # doesn't retry with a "fixed" payload — same doctrine as the
            # login honeypot returning a generic auth failure instead of
            # a "you're a bot" message. Nothing is actually created.
            return Response(
                {
                    "message": "Account created. You'll receive an email with your login link and temporary password once your workspace is ready.",
                    "subdomain": data.get("subdomain") or "",
                    "email": str(data.get("email", "")).strip().lower(),
                },
                status=status.HTTP_201_CREATED,
            )

        token_problem = form_token_problem(data.get("form_token"), "signup")
        if token_problem:
            logger.warning(f"[Signup] Refused ({token_problem}) IP={ip} email={data.get('email')!r}")
            # An expired page is a person who left the tab open — don't count it.
            if token_problem != "expired_form_token":
                note_rejection(ip, token_problem, "signup")
            return Response({"error": FORM_EXPIRED_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)

        required = ["org_name", "first_name", "last_name", "email", "phone"]
        missing = [f for f in required if not str(data.get(f, "")).strip()]
        if missing:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = data["email"].strip().lower()
        from clients.utils import normalize_client_phone
        from settings.models.localization_settings import COUNTRIES, country_for_currency
        picked = str(data.get("country", "")).strip().upper()
        market = COUNTRIES.get(picked) or COUNTRIES.get(country_for_currency(picked))
        try:
            phone = normalize_client_phone(data["phone"], dial_code=market and market["phone_code"])
        except ValueError as exc:
            return Response({"error": str(exc), "field": "phone"}, status=status.HTTP_400_BAD_REQUEST)
        org_name = data["org_name"].strip()
        first_name = data["first_name"].strip()
        last_name = data["last_name"].strip()
        plan_slug = data.get("plan_slug", "").strip().lower()

        # Typos — a real person's mistake, so not counted towards an IP ban.
        # The workspace's login details go to this address; a wrong one
        # means they can never get in (Thusano, 2026-12-05).
        confirm = str(data.get("email_confirm", "")).strip().lower()
        if confirm and confirm != email:
            return Response(
                {"error": "The two email addresses don't match. Please check them.", "field": "email"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from lendpoint.common.email_typos import suggest_email
        suggestion = suggest_email(email)
        if suggestion:
            return Response(
                {"error": f"Did you mean {suggestion}? Please check your email address.",
                 "field": "email", "suggestion": suggestion},
                status=status.HTTP_400_BAD_REQUEST,
            )

        problem = email_problem(email)
        if problem:
            logger.warning(f"[Signup] Rejected {problem} email {email} IP={ip}")
            note_rejection(ip, f"{problem}_email", "signup")
            return Response(
                {"error": EMAIL_REJECTED_MESSAGE, "field": "email"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        conflict = self._check_duplicates(email, phone, org_name)
        if conflict:
            return Response(conflict, status=status.HTTP_400_BAD_REQUEST)

        quota = signup_quota_reached(ip)
        if quota:
            logger.warning(f"[Signup] {quota} trial quota reached — refused {email} IP={ip}")
            SecurityAlertService.alert(
                "Signup quota reached",
                f"Trial signups paused ({quota} limit). Refused {org_name} <{email}> IP={ip}. "
                f"Possible fake-signup flood — check new workspaces.",
                key=f"signup_quota:{quota}",
            )
            return Response(
                {"error": "We've received a lot of sign-ups in a short time. Please try again "
                          "later, or WhatsApp us on 0799 043 853 and we'll open your workspace."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        subdomain = data.get("subdomain", "").strip().lower()
        if not subdomain:
            subdomain = self._generate_subdomain(org_name)
        else:
            # Client.objects.create() skips the model's RegexValidator, and the
            # subdomain becomes the Postgres schema name — validate it here.
            from clients.utils import SUBDOMAIN_RE, is_reserved_subdomain
            if not SUBDOMAIN_RE.match(subdomain):
                return Response(
                    {"error": "Subdomain may only contain lowercase letters, numbers and hyphens."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if is_reserved_subdomain(subdomain):
                return Response(
                    {"error": f"'{subdomain}' is a reserved subdomain. Please choose another."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if Client.objects.filter(subdomain=subdomain).exists():
            return Response(
                {"error": f"Subdomain '{subdomain}' is already taken. Please choose another."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Every self-service signup is a trial, and trials run on Professional
        # (TRIAL_PLAN_SLUG) whichever plan they clicked — they choose what to
        # pay for at the end. Only an Enterprise enquiry keeps its own preset.
        from subscriptions.presets import TRIAL_PLAN_SLUG
        if plan_slug != "enterprise":
            plan_slug = TRIAL_PLAN_SLUG

        ref_code = data.get("ref", "").strip().upper()
        referred_by = Client.objects.filter(referral_code=ref_code).first() if ref_code else None

        try:
            with transaction.atomic():
                client = Client.objects.create(
                    subdomain=subdomain,
                    organization_name=org_name,
                    organization_email=email,
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=phone,
                    plan_slug=plan_slug,
                    status=Client.Status.PENDING,
                    is_active=True,
                    email_verified=True,
                    referred_by=referred_by,
                )
        except Exception as exc:
            logger.error(f"[Signup] Failed for {email}: {exc}", exc_info=True)
            return Response(
                {"error": "Could not create your account. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # Workspace provisioning is queued by the Client post_save signal
        # (clients/signals.py::handle_client_creation), which fires exactly
        # once via transaction.on_commit for any client created with
        # status=PENDING. Do NOT also queue create_client_schema here —
        # doing so previously caused two concurrent provisioning runs for
        # the same client, racing on the same Postgres schema (e.g. both
        # attempting migrate_schemas and colliding on CREATE TABLE).
        # If the broker is unavailable when the signal fires,
        # reprovision_stuck_tenants (beat, every 15 min) will detect the
        # PENDING client and re-queue automatically.
        record_signup(ip)
        consume_form_token(data.get("form_token"))

        # Passed every check but still looks fake (placeholder phone, "Probe"/
        # "Test" names, timestamps) → SMS + phone the operator to look now.
        suspicion = signup_suspicion(org_name, first_name, last_name, email, phone)
        if suspicion:
            SecurityAlertService.alert(
                "Suspicious signup",
                f"{org_name} <{email}> {phone} subdomain={subdomain} ip={ip}: {'; '.join(suspicion)}",
                key=email,
            )
        logger.info(f"[Signup] New trial: {org_name} ({email}) subdomain={subdomain} plan={plan_slug} IP={ip}")

        return Response(
            {
                "message": "Account created. You'll receive an email with your login link and temporary password once your workspace is ready.",
                "subdomain": subdomain,
                "email": email,
            },
            status=status.HTTP_201_CREATED,
        )

    def _check_duplicates(self, email: str, phone: str, org_name: str):
        _STATUS_HINTS = {
            Client.Status.PENDING: (
                "registered and is being set up. Check your email for your login details."
            ),
            Client.Status.CREATING: (
                "registered and workspace creation is in progress. "
                "You'll receive an email when it's ready."
            ),
            Client.Status.ACTIVE: (
                "already active. Please log in, or use 'Forgot password' if needed."
            ),
            Client.Status.SUSPENDED: (
                "suspended. Please contact support to reactivate your account."
            ),
            Client.Status.ARCHIVED: (
                "archived. Please contact support if you'd like to restore it."
            ),
        }

        def _hint(client):
            return _STATUS_HINTS.get(client.status, "already registered.")

        existing = Client.objects.filter(organization_email__iexact=email).first()
        if existing:
            return {"error": f"An account with this email is {_hint(existing)}", "field": "email"}

        from clients.utils import client_phone_variants
        existing = Client.objects.filter(phone_number__in=client_phone_variants(phone)).first()
        if existing:
            return {"error": f"An account with this phone number is {_hint(existing)}", "field": "phone"}

        existing = Client.objects.filter(organization_name__iexact=org_name).first()
        if existing:
            return {
                "error": f"An organization named '{org_name}' is {_hint(existing)}",
                "field": "org_name",
            }

        return None

    def _generate_subdomain(self, org_name: str) -> str:
        from clients.utils import make_unique_subdomain
        return make_unique_subdomain(
            org_name, lambda s: Client.objects.filter(subdomain=s).exists()
        )
