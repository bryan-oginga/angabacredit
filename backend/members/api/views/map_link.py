"""
POST /api/v1/members/map-link/   {"text": "<Google Maps link or 'lat, lng'>"}
  → {"latitude": "-1.292100", "longitude": "36.821900"}

Used by the location pin forms (client home/business, collateral). Short
links (maps.app.goo.gl) are resolved server-side; browsers can't follow them.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.geo import parse_map_link
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, IsStaff


class MapLinkView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsStaff]
    throttle_scope = "staff_write"

    def post(self, request):
        try:
            lat, lng = parse_map_link(str(request.data.get("text") or ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"latitude": str(lat), "longitude": str(lng)})
