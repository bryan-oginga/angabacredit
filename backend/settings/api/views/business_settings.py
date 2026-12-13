from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from settings.models.organization_profile import OrganizationProfile, default_organization_name


class BusinessSettingsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        profile, _ = OrganizationProfile.objects.get_or_create(
            id=1,
            defaults={"organization_name": default_organization_name(), "country": "Kenya"},
        )

        logo_url = None
        if profile.logo:
            url = profile.logo.url
            logo_url = url if url.startswith("http") else request.build_absolute_uri(url)

        return Response({
            "name":     profile.organization_name,
            "logo_url": logo_url,
            "address":  profile.physical_address,
            "phone":    profile.primary_phone,
            "email":    profile.primary_email,
            "website":  profile.website,
        })
