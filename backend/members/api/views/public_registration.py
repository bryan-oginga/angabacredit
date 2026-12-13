import logging

from django.db import transaction

from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from members.models import Member
from members.models.member_access_channel import MemberAccessChannel, AccessChannel
from members.utils.normalize_phone import normalize_phone
from members.services.member_approval import self_registration_enabled
from tenant_accounts.models import TenantUser

logger = logging.getLogger("members")


def _default_branch():
    """Same rule as AddMemberSerializer: the Main Branch on multi-branch
    plans, nothing otherwise."""
    from branch.utils import get_or_create_main_branch
    from settings.models.tenant_features import TenantFeatures
    if TenantFeatures.for_tenant().is_enabled("multi_branch"):
        return get_or_create_main_branch()
    return None


def register_pending_member(data, source):
    """
    Create a self-registered client: a PENDING member (no password, no SMS)
    with web + mobile access channels ready, waiting for staff to approve
    them. Shared by the web /register form and the mobile app's /auth/join/,
    so both behave alike.
    Raises ValueError on a duplicate identity. Runs in the tenant schema.
    """
    referrer_text = (data.get("referrer") or "").strip()
    # A sign-up link's ?ref=<code> wins; otherwise try the "who referred you?" text.
    from commissions.services.referrals import resolve_referrer
    ref_member, ref_staff = resolve_referrer(data.get("ref"))
    if not (ref_member or ref_staff):
        ref_member, ref_staff = resolve_referrer(referrer_text)
    with transaction.atomic():
        tenant_user = TenantUser.objects.create_member(
            first_name=data["first_name"].strip(),
            last_name=data["last_name"].strip(),
            phone_number=data["phone_number"],
            email=data.get("email") or None,
            branch=_default_branch(),
            created_by="self-registration",
        )
        member = Member.objects.create(
            tenant_user=tenant_user,
            id_number=(data.get("id_number") or "").strip() or None,
            town=(data.get("town") or "").strip() or None,
            referrer_details=referrer_text,
            referred_by=ref_member,
            referred_by_staff=ref_staff,
            registration_source=source,
        )
        for ch in (AccessChannel.WEB, AccessChannel.MOBILE):
            MemberAccessChannel.objects.update_or_create(member=member, channel=ch, defaults={"is_enabled": True})

    logger.info(
        "[SelfRegistration] %s via %s: member %s pending approval (referrer=%r)",
        tenant_user.user.tenant_schema if tenant_user.user else "?", source,
        member.membership_number, referrer_text,
    )
    return member


REGISTRATION_MESSAGE = (
    "Thank you! Your details have been sent. Your institution will contact you to "
    "complete your registration, and your login details will arrive by SMS once it's approved."
)


class PublicRegistrationSerializer(serializers.Serializer):
    first_name   = serializers.CharField(max_length=150)
    last_name    = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=20)
    email        = serializers.EmailField(required=False, allow_blank=True)
    id_number    = serializers.CharField(max_length=20, required=False, allow_blank=True)
    town         = serializers.CharField(max_length=100, required=False, allow_blank=True)
    referrer     = serializers.CharField(max_length=255, required=False, allow_blank=True)
    # The referral code from the sign-up link (?ref=): a membership number or staff ID.
    ref          = serializers.CharField(max_length=64, required=False, allow_blank=True)
    # Hidden in the form; people never fill it, bots usually do.
    website      = serializers.CharField(required=False, allow_blank=True)

    def validate_phone_number(self, value):
        normalized = normalize_phone(value)
        if normalized.startswith("Invalid"):
            raise serializers.ValidationError("Enter a valid phone number, e.g. 0712345678.")
        if TenantUser.objects.filter(phone_number=normalized).exists():
            raise serializers.ValidationError(
                "This phone number is already registered. Contact the organization if you need help."
            )
        return normalized

    def validate_email(self, value):
        value = (value or "").strip().lower()
        if value and TenantUser.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value


class PublicMemberRegistrationView(APIView):
    """
    GET  /api/v1/members/public-registration/  — is the form open + branding
    POST /api/v1/members/public-registration/  — submit an application

    Public (no login), tenant resolved from the subdomain's X-Tenant header
    like every other web call. Only open while Governance → "Allow
    Self-Registration" is on. An application is a PENDING member (a lead):
    no password, no SMS, not activated. Staff follow up, complete the
    profile and activate through the normal flow — which is what sends
    the member their login credentials.
    """
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "public_member_registration"

    def get_throttles(self):
        # The scoped (10/hour) limit is for submissions; loading the page
        # only counts against the general anon rate. Submissions are also
        # capped per /24 and per tenant (2026-12-03: a script on rotating
        # IPs created 5 fake clients in the demo tenant).
        from rest_framework.throttling import ScopedRateThrottle
        from lendpoint.common.abuse_guard import SubnetRegistrationThrottle, TenantRegistrationThrottle
        throttles = super().get_throttles()
        if self.request.method != "POST":
            return [t for t in throttles if not isinstance(t, ScopedRateThrottle)]
        # Only where scoped throttling is switched on (prod), like the rest.
        if any(isinstance(t, ScopedRateThrottle) for t in throttles):
            throttles += [SubnetRegistrationThrottle(), TenantRegistrationThrottle()]
        return throttles

    def get(self, request):
        from lendpoint.common.abuse_guard import issue_form_token
        from settings.models.organization_profile import OrganizationProfile
        profile = OrganizationProfile.objects.first()
        name = (profile and (profile.trading_name or profile.organization_name)) or request.tenant.organization_name
        logo = request.build_absolute_uri(profile.logo.url) if profile and profile.logo else None

        # Name the person whose sign-up link this is, so the applicant sees who referred them.
        from commissions.services.referrals import resolve_referrer
        ref_member, ref_staff = resolve_referrer(request.query_params.get("ref"))
        referrer_name = ref_member.full_name if ref_member else (ref_staff.full_name if ref_staff else None)

        return Response({
            "enabled": self_registration_enabled(),
            "organization_name": name,
            "logo": logo,
            "referrer_name": referrer_name,
            # Must come back with the submission (abuse_guard form token).
            "form_token": issue_form_token("member_registration"),
        })

    def post(self, request):
        if not self_registration_enabled():
            return Response(
                {"success": False, "message": "Online registration is currently closed for this organization."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from lendpoint.common.abuse_guard import (
            EMAIL_REJECTED_MESSAGE, FORM_EXPIRED_MESSAGE, consume_form_token, email_problem,
            form_token_problem, note_rejection, scripted_client,
        )
        from lendpoint.common.client_ip import get_client_ip
        ip = get_client_ip(request)
        if scripted_client(request):
            logger.warning("[PublicRegistration] refused scripted client IP=%s UA=%r",
                           ip, request.META.get("HTTP_USER_AGENT", "")[:120])
            note_rejection(ip, "scripted_client", "member_registration")
            return Response(
                {"success": False, "message": "Please register from the registration page in your browser."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PublicRegistrationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"success": False, "message": "Please fix the errors below.", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = serializer.validated_data

        if data.get("website"):
            logger.info("[PublicRegistration] honeypot tripped, discarding IP=%s", ip)
            note_rejection(ip, "honeypot", "member_registration")
            return Response({"success": True, "message": "Registration received."}, status=status.HTTP_201_CREATED)

        # The form must have been opened (GET hands out the token) — a script
        # POSTing straight to the API has none.
        token = request.data.get("form_token")
        token_problem = form_token_problem(token, "member_registration")
        if token_problem:
            logger.warning("[PublicRegistration] refused (%s) IP=%s", token_problem, ip)
            if token_problem != "expired_form_token":
                note_rejection(ip, token_problem, "member_registration")
            return Response({"success": False, "message": FORM_EXPIRED_MESSAGE},
                            status=status.HTTP_400_BAD_REQUEST)

        problem = data.get("email") and email_problem(data["email"])
        if problem:
            logger.warning("[PublicRegistration] rejected %s email %s IP=%s", problem, data["email"], ip)
            note_rejection(ip, f"{problem}_email", "member_registration")
            return Response(
                {"success": False, "message": "Please fix the errors below.",
                 "errors": {"email": [EMAIL_REJECTED_MESSAGE]}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            register_pending_member(data, Member.RegistrationSource.WEB_SELF)
        except ValueError as exc:
            # Duplicate identity caught by TenantUserManager.
            return Response({"success": False, "message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        consume_form_token(token)

        # "activated" stays in the response for older clients; sign-ups always wait for approval.
        return Response(
            {"success": True, "activated": False, "message": REGISTRATION_MESSAGE},
            status=status.HTTP_201_CREATED,
        )
