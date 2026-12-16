import logging

from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework import serializers as drf_serializers

from settings.models.organization_profile import OrganizationProfile, default_organization_name
from settings.models.localization_settings import LocalizationSettings
from settings.models.financial_settings import FinancialSettings
from settings.models.governance_settings import GovernanceSettings
from settings.models.notification_prefferences import NotificationPreferences
from settings.models.tenant_features import TenantFeatures
from rest_framework.permissions import AllowAny

# Settings fields that are billed as plan-gated add-ons rather than
# baseline org configuration. Map: section name -> (feature_key, fields).
#
# _check_gated_fields() below blocks the WHOLE request with 403 if any of
# these fields are merely PRESENT in the payload — not just if their value
# changed. The frontend (OrganizationSettingsModal.jsx onSubmit) must only
# include a section's gated fields when isFeatureEnabled(feature_key) is
# true; otherwise tenants without that feature can't save the rest of the
# section either (see: custom_branding incident). Keep this map
# and the frontend's per-field isFeatureEnabled(...) checks in sync.
_GATED_SECTION_FIELDS = {
    "profile": ("custom_branding", {"logo", "brand_primary_color", "brand_secondary_color", "brand_accent_color"}),
}

from settings.api.serializers.organization_serializer import (
    OrganizationProfileSerializer,
    LocalizationSettingsSerializer,
    FinancialSettingsSerializer,
    GovernanceSettingsSerializer,
    CombinedOrganizationSettingsSerializer,
    NotificationPreferencesSerializer
)

logger = logging.getLogger(__name__)


class OrganizationSettingsView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser, JSONParser)

    # ---------------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------------

    def get_permissions(self):
        # GET is public — anyone (including unauthenticated SPA) can read settings
        if self.request.method == "GET":
            return [AllowAny()]
        # Changing settings is admin-only (role_policy.ADMIN_ONLY_AREAS): they
        # include commission rates staff would earn from.
        from tenant_accounts.permissions.common import HasTenantProfile
        from tenant_accounts.permissions.staff import IsBusinessAdmin
        return [IsAuthenticated(), HasTenantProfile(), IsBusinessAdmin()]

    def _get_or_create_all(self):
        """
        Exactly ONE row per table per tenant schema.
        django-tenants ensures schema routing.
        """
        from settings.utils import ensure_localization_settings
        localization = ensure_localization_settings(getattr(self.request, "tenant", None))

        profile, _ = OrganizationProfile.objects.get_or_create(
            id=1,
            defaults={
                'organization_name': default_organization_name(),
                'country': localization.market['name'],
                'brand_primary_color': '#194335',
            },
        )

        financial, _ = FinancialSettings.objects.get_or_create(id=1)

        governance, _ = GovernanceSettings.objects.get_or_create(id=1)

        notifications, _ = NotificationPreferences.objects.get_or_create(
            id=1,
            defaults={'email_enabled': True},
        )

        return profile, localization, financial, governance, notifications

    def _serialize_all(self, profile, localization, financial, governance, notifications, request=None):
        profile_data = dict(OrganizationProfileSerializer(
            profile, context={'request': request}
        ).data)
        # Read-only, from the public Client row: the code clients enter when
        # they sign up in the mobile app. Shown on the Organization card.
        tenant = getattr(request, 'tenant', None) if request is not None else None
        profile_data['organization_code'] = getattr(tenant, 'organization_code', None)

        payload = {
            'profile':       profile_data,
            'localization':  LocalizationSettingsSerializer(localization).data,
            'financial':     FinancialSettingsSerializer(financial).data,
            'governance':    GovernanceSettingsSerializer(governance).data,
            'notifications': NotificationPreferencesSerializer(notifications).data,
            'is_configured': bool(
                profile_data.get('organization_name')
                and profile_data.get('primary_email')
                and profile_data.get('primary_phone')
            ),
        }
        return payload  # ← return plain dict, skip CombinedOrganizationSettingsSerializer

    def _parse_multipart(self, data, files):
        """
        Convert:
        profile.organization_name=ABC
        profile.logo=<file>
        into nested dicts.
        """
        sections = {}

        for key, value in data.items():
            if '.' in key:
                section, field = key.split('.', 1)
                sections.setdefault(section, {})[field] = value

        for key, file in files.items():
            if '.' in key:
                section, field = key.split('.', 1)
                sections.setdefault(section, {})[field] = file

        return sections

    @staticmethod
    def _apply_country(loc, section_data):
        """
        The country is the one localization choice: currency + symbol, phone
        dial code and number locale always follow it, and so do timezone and
        language unless the caller sent its own. A request with only a
        currency (older clients) is read as that currency's country. The
        organization profile's country is kept the same.
        """
        from settings.models.localization_settings import COUNTRIES, country_for_currency
        keys = set(section_data.keys())
        if "country_code" not in keys and "currency_code" in keys:
            if loc.market["currency"] != loc.currency_code or loc.country_code not in COUNTRIES:
                loc.country_code = country_for_currency(loc.currency_code) or loc.country_code
        elif "country_code" not in keys:
            return
        changed = loc.sync_from_country(keep=keys & {"timezone", "default_language"})
        if "country_code" not in keys:
            changed.append("country_code")
        if changed:
            loc.save(update_fields=changed)
        OrganizationProfile.objects.filter(id=1).update(country=loc.country_name)

    # Legacy currency codes renamed in v2 of the localization model.
    _CURRENCY_RENAMES = {"UGS": "UGX", "ZK": "ZMW"}

    def _normalize_legacy_codes(self, section_data):
        """Transparently upgrade old currency codes so stale clients don't 400."""
        code = section_data.get("currency_code")
        if code in self._CURRENCY_RENAMES:
            section_data = dict(section_data)
            section_data["currency_code"] = self._CURRENCY_RENAMES[code]
        return section_data

    def _coerce_booleans(self, section_data, serializer_class):
        bool_fields = {
            name
            for name, field in serializer_class().fields.items()
            if isinstance(field, drf_serializers.BooleanField)
        }

        coerced = dict(section_data)
        for field in bool_fields:
            if field in coerced and isinstance(coerced[field], str):
                coerced[field] = coerced[field].lower() in ('true', '1', 'yes', 'on')

        return coerced

    # ---------------------------------------------------------------
    # HTTP methods
    # ---------------------------------------------------------------

    def get(self, request):
        try:
            instances = self._get_or_create_all()
            return Response(
                self._serialize_all(*instances, request=request),
                status=status.HTTP_200_OK,
            )
        except Exception:
            logger.exception("Failed to load organization settings")
            return Response(
                {"error": "Failed to load settings"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @transaction.atomic
    def patch(self, request):
        return self._update(request, partial=True)

    @transaction.atomic
    def put(self, request):
        return self._update(request, partial=False)

    def _check_gated_fields(self, data):
        """
        Blocks writes to plan-gated settings fields (e.g. custom branding)
        when the tenant's plan doesn't include that feature. Returns a 403
        Response if blocked, else None.
        """
        tf = TenantFeatures.for_tenant()

        for section, (feature_key, gated_fields) in _GATED_SECTION_FIELDS.items():
            section_data = data.get(section)
            if not section_data:
                continue

            touched = gated_fields.intersection(section_data.keys())
            if touched and not tf.is_enabled(feature_key):
                return Response(
                    {
                        "error": (
                            f"'{feature_key}' is not included in your current plan. "
                            "Upgrade your subscription to change these settings."
                        ),
                        "blocked_fields": sorted(touched),
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
        return None

    def _update(self, request, partial):
        try:
            if request.content_type and 'multipart' in request.content_type:
                data = self._parse_multipart(request.data, request.FILES)
                is_multipart = True
            else:
                data = request.data
                is_multipart = False

            profile, localization, financial, governance, notifications = self._get_or_create_all()

            gate_error = self._check_gated_fields(data)
            if gate_error:
                return gate_error

            section_map = {
                'profile': (profile, OrganizationProfileSerializer),
                'localization': (localization, LocalizationSettingsSerializer),
                'financial': (financial, FinancialSettingsSerializer),
                'governance': (governance, GovernanceSettingsSerializer),
                'notifications': (notifications, NotificationPreferencesSerializer),
            }

            errors = {}

            for section, (instance, serializer_cls) in section_map.items():
                if section not in data:
                    continue

                section_data = data.get(section, {})

                if section == "localization":
                    section_data = self._normalize_legacy_codes(section_data)
                if is_multipart:
                    section_data = self._coerce_booleans(section_data, serializer_cls)

                serializer = serializer_cls(
                    instance,
                    data=section_data,
                    partial=partial,
                )

                if serializer.is_valid():
                    saved = serializer.save()
                    if section == "localization":
                        self._apply_country(saved, section_data)
                else:
                    errors[section] = serializer.errors

            if errors:
                transaction.set_rollback(True)
                return Response(
                    {'errors': errors},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                from tenantaudit.utils import log_admin_action
                changed_sections = [s for s in section_map if s in data]
                log_admin_action(
                    user=request.user, action="update", request=request,
                    content_object=profile,
                    metadata={"field": "organization_settings", "sections_changed": changed_sections},
                )
            except Exception:
                logger.exception("Audit log failed for organization settings update")

            updated = self._get_or_create_all()
            return Response(
                self._serialize_all(*updated, request=request),
                status=status.HTTP_200_OK,
            )

        except Exception:
            logger.exception("Failed to update organization settings")
            return Response(
                {'error': 'Update failed'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )