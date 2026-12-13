from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from settings.mixins import LocalizationMixin

class LocalizationSettingsView(LocalizationMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(self.get_currency_context())

class CountriesView(APIView):
    """
    GET /api/v1/settings/countries/ — every supported country (Africa + Europe) with its
    currency, symbol, dial code, timezone and language. The one list the
    settings form and signup page read (settings.models.localization_settings.COUNTRIES).
    """
    permission_classes = [AllowAny]
    authentication_classes = []
    # A fixed list with nothing to protect. Without this it counts as "anon" (100/hour per IP), which
    # everyone behind one mobile-network address shares, signed in or not.
    throttle_classes = []

    def get(self, request):
        from settings.models.localization_settings import countries_payload, LANGUAGES
        return Response({
            "countries": countries_payload(),
            "languages": [{"code": c, "label": l} for c, l in LANGUAGES.items()],
        })
