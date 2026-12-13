# accounts/api/views/profile.py
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser  # ← add these

from accounts.api.serializers.profile import UserProfileSerializer, UserProfileUpdateSerializer


class UserProfileView(APIView):
    # Uses the global TenantJWTAuthentication (settings REST_FRAMEWORK). It
    # used to override it with plain JWTAuthentication, which skipped the
    # token-tenant match and the member access-channel check — a member whose
    # app/web access was switched off could still read their profile.
    permission_classes     = [IsAuthenticated]
    parser_classes         = [MultiPartParser, FormParser, JSONParser]  # ← accept all three

    def get(self, request):
        serializer = UserProfileSerializer(
            request.user,
            context={"request": request},
        )
        return Response(serializer.data)

    def put(self, request):
        serializer = UserProfileUpdateSerializer(
            request.user,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        out = UserProfileSerializer(request.user, context={"request": request})
        return Response(out.data)

    def patch(self, request):
        return self.put(request)