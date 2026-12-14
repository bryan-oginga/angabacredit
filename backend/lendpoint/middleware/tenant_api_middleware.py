import ipaddress

from django.http import JsonResponse
from django_tenants.utils import get_tenant_model, get_public_schema_name
from django.db import connection
from django.conf import settings
from django.utils import timezone


class APITenantMiddleware:

    PUBLIC_PATHS = (

        '/admin/',
        '/health/',
        '/static/',
        '/media/',
        '/ussd/',

        # ✅ External service callbacks — no auth headers possible
        '/integrations/',
        '/api/integrations/ussd/',
        '/api/integrations/c2b/',
        '/api/integrations/b2c/',
        '/super-admin/',

        # ✅ Public self-serve endpoints — no tenant context needed
        '/api/v1/onboarding/',
        '/api/v1/subscriptions/',

    )

    LOCAL_DOMAINS = ("localhost", "127.0.0.1", "127.0.0.1.nip.io")
    PROD_API_DOMAIN = f"api.{settings.BASE_DOMAIN}"
    # Single-organisation deployment: the staff (admin.) and client (clients.)
    # portal hosts serve this one workspace → SINGLE_TENANT_SCHEMA.
    PORTAL_SUBDOMAINS = ("admin", "clients", "shareholders")

    # ✅ Reachable even while a tenant is suspended — login itself, the
    # read-only tenant settings the frontend renders unconditionally on
    # every page load (organization branding/locale + the features flag
    # the paywall redirect itself depends on), and the billing endpoints
    # needed to actually pay and unlock. Without '/api/v1/settings/' here,
    # LocalizationProvider's unconditional organization-settings fetch on
    # app boot 402s before login even completes, hard-redirecting the
    # user off the login page itself.
    ALLOWED_WHEN_SUSPENDED = (
        '/api/v1/auth/',
        '/api/v1/settings/',
        '/api/v1/billing/',
    )

    # ✅ API path prefixes that are backed by SHARED_APPS models (or are
    # otherwise meant to run against the public schema). Everything else
    # under /api/ is backed by TENANT_APPS models and must never execute
    # against the public schema — doing so raises raw UndefinedTable
    # errors instead of a clean 4xx.
    @staticmethod
    def _is_dev_lan_ip(hostname):
        """DEBUG only: a phone running the mobile app in Expo Go reaches this
        machine by its Wi-Fi IP (e.g. 192.168.0.102), not "localhost" —
        treat private IPs like localhost so X-Tenant routing applies."""
        if not settings.DEBUG:
            return False
        try:
            return ipaddress.ip_address(hostname).is_private
        except ValueError:
            return False

    PUBLIC_SCHEMA_API_PREFIXES = (
        '/api/v1/auth/',
        '/api/v1/super-admin/',
        '/api/v1/onboarding/',
        '/api/v1/subscriptions/',
        '/api/v1/clients/',
        '/api/v1/billing/',
        '/api/v1/blog/',
        '/api/v1/platform-audits/',
        '/api/v1/admin-support/',
        '/api/v1/communications/',
        '/api/v1/leads/',
    )

    def __init__(self, get_response):
        self.get_response = get_response
        self._public_tenant = None

    def _get_public_tenant(self):
        if self._public_tenant is None:
            TenantModel = get_tenant_model()
            try:
                self._public_tenant = TenantModel.objects.get(
                    schema_name=get_public_schema_name()
                )
            except TenantModel.DoesNotExist:
                self._public_tenant = TenantModel(schema_name=get_public_schema_name())
        return self._public_tenant

    def _activate_tenant_timezone(self):
        """
        Activate the current tenant's configured timezone (LocalizationSettings.timezone)
        so date-boundary lookups (__date filters, "today" stats) line up with the
        tenant's local calendar day instead of settings.TIME_ZONE.
        Must be called AFTER connection.set_tenant()/set_schema_to_public() so the
        query hits the right schema.
        """
        tz_name = None
        try:
            from settings.models.localization_settings import LocalizationSettings
            tz_name = LocalizationSettings.objects.values_list("timezone", flat=True).first()
        except Exception:
            tz_name = None

        if tz_name:
            timezone.activate(tz_name)
        else:
            timezone.deactivate()

    def _is_ip_address(self, hostname):
        try:
            ipaddress.ip_address(hostname)
            return True
        except ValueError:
            return False

    def _suspension_response(self, request, tenant):
        """
        Returns a 402 JsonResponse if this tenant is suspended (trial expired,
        non-payment, etc.) and the request isn't on the paywall allowlist.
        Returns None to let the request through.
        """
        if not request.path.startswith('/api/'):
            return None
        if tenant.is_active and tenant.status != tenant.Status.SUSPENDED:
            return None
        if request.path.startswith(self.ALLOWED_WHEN_SUSPENDED):
            return None
        # The paywall page lists plans to choose from — read-only access only.
        if request.method == "GET" and request.path.startswith('/api/v1/subscriptions/plans/'):
            return None
        return JsonResponse(
            {
                "error": "tenant_suspended",
                "reason": tenant.suspension_reason,
                "message": "Your workspace access has been paused. Choose a plan to continue.",
            },
            status=402,
        )


    def __call__(self, request):
        # 0️⃣ CORS preflight — let pass untouched
        if request.method == "OPTIONS":
            return self.get_response(request)

        hostname = request.get_host().split(':')[0]

        # 1️⃣ Public paths — bypass ALL tenant/auth logic
        if request.path.startswith(self.PUBLIC_PATHS):
            connection.set_schema_to_public()
            request.tenant = self._get_public_tenant()
            request.urlconf = settings.PUBLIC_SCHEMA_URLCONF
            timezone.deactivate()
            return self.get_response(request)

        # 2️⃣ API domain
        if hostname in self.LOCAL_DOMAINS or hostname == self.PROD_API_DOMAIN or self._is_dev_lan_ip(hostname):
            if request.path.startswith('/api/'):
                tenant_identifier = request.headers.get('X-Tenant')

                if not tenant_identifier:
                    return JsonResponse(
                        {"error": "X-Tenant header required for API calls"},
                        status=400
                    )

                # ✅ Super admin / public schema requests — only allowed for
                # paths actually backed by SHARED_APPS models. A tenant-only
                # path (e.g. /api/v1/analytics/) requesting 'public' means
                # the caller never resolved a real tenant — reject cleanly
                # instead of letting a TENANT_APPS model 500 on a missing table.
                if tenant_identifier.lower() == 'public':
                    if not request.path.startswith(self.PUBLIC_SCHEMA_API_PREFIXES):
                        return JsonResponse(
                            {"error": f"'{request.path}' requires a tenant — 'public' is not valid here"},
                            status=403
                        )
                    connection.set_schema_to_public()
                    request.tenant = self._get_public_tenant()
                    request.urlconf = settings.PUBLIC_SCHEMA_URLCONF
                    timezone.deactivate()
                    return self.get_response(request)

                # Normalize: subdomains with hyphens map to schema_names with
                # underscores (e.g. "dan-lock" → "dan_lock").
                schema_name = tenant_identifier.lower().replace("-", "_")

                TenantModel = get_tenant_model()
                try:
                    tenant = TenantModel.objects.get(schema_name=schema_name)
                except TenantModel.DoesNotExist:
                    return JsonResponse(
                        {"error": f"Tenant '{tenant_identifier}' not found"},
                        status=404
                    )

                connection.set_tenant(tenant)
                request.tenant = tenant
                request.urlconf = settings.TENANT_SCHEMA_URLCONF
                self._activate_tenant_timezone()

                blocked = self._suspension_response(request, tenant)
                if blocked is not None:
                    return blocked

                return self.get_response(request)


        # 3️⃣ Subdomains
        # The bare BASE_DOMAIN ("lendpoint.africa") has a dot, so its first
        # label ("lendpoint") would be treated as a tenant subdomain, miss,
        # and redirect to https://BASE_DOMAIN — itself — in an endless loop.
        # It's the public site, same as www, so let it fall through.
        if (
            '.' in hostname
            and not self._is_ip_address(hostname)
            and hostname != settings.BASE_DOMAIN
        ):
            subdomain = hostname.split('.')[0]
            if subdomain.lower() != 'www':
                # Hyphens in subdomains map to underscores in schema_names
                schema_name = subdomain.lower().replace("-", "_")
                if subdomain.lower() in self.PORTAL_SUBDOMAINS:
                    schema_name = settings.SINGLE_TENANT_SCHEMA
                TenantModel = get_tenant_model()
                try:
                    tenant = TenantModel.objects.get(schema_name=schema_name)
                    connection.set_tenant(tenant)
                    request.tenant = tenant
                    request.urlconf = settings.TENANT_SCHEMA_URLCONF
                    self._activate_tenant_timezone()
                except TenantModel.DoesNotExist:
                    # API request from unknown subdomain → JSON error
                    if request.path.startswith('/api/'):
                        return JsonResponse(
                            {"error": f"Tenant '{subdomain}' not found"},
                            status=404
                        )
                    # Browser request → redirect to main landing page
                    from django.shortcuts import redirect
                    return redirect(f"https://{settings.BASE_DOMAIN}")

                blocked = self._suspension_response(request, tenant)
                if blocked is not None:
                    return blocked

                return self.get_response(request)

        # Fallback → public
        connection.set_schema_to_public()
        request.tenant = self._get_public_tenant()
        request.urlconf = settings.PUBLIC_SCHEMA_URLCONF
        timezone.deactivate()
        return self.get_response(request)


