import logging
import time

from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, requires_feature
from partner_api.authentication import ApiKeyAuthentication, client_ip
from partner_api.models import ApiRequestLog
from partner_api.permissions import ApiKeyRateThrottle
from tenant_accounts.permissions.staff import IsBusinessAdmin

logger = logging.getLogger("partner_api")

# Partner API is sold on request: super admin switches on "api_access" for the tenant.
ApiAccess = requires_feature("api_access")


class PartnerPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class PartnerAPIView(APIView):
    """Base for every endpoint a lender's system calls with an API key."""
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [IsAuthenticated, ApiAccess]
    parser_classes = [JSONParser]
    throttle_classes = [ApiKeyRateThrottle]

    def initial(self, request, *args, **kwargs):
        request._partner_started = time.monotonic()
        super().initial(request, *args, **kwargs)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        self._log(request, response)
        return response

    def _log(self, request, response):
        try:
            started = getattr(request, "_partner_started", None)
            key = getattr(request, "_partner_api_key", None)
            prefix = getattr(request, "_partner_key_prefix", "")
            if key is None and not prefix:
                return  # no key presented at all — nothing to attribute
            ApiRequestLog.objects.create(
                api_key=key,
                key_prefix=key.prefix if key else prefix,
                method=request.method,
                path=request.path[:255],
                status_code=response.status_code,
                ip_address=client_ip(request),
                duration_ms=int((time.monotonic() - started) * 1000) if started else 0,
            )
        except Exception:
            logger.exception("Failed to write partner API request log")

    def paginate(self, queryset, serializer_class):
        paginator = PartnerPagination()
        page = paginator.paginate_queryset(queryset, self.request, view=self)
        return paginator.get_paginated_response(serializer_class(page, many=True).data)


class ManageAPIView(APIView):
    """Base for the admin screens that create keys and webhooks (staff JWT)."""
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin, ApiAccess]
