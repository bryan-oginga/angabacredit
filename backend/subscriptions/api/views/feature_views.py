import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from subscriptions.models.plan_features import Feature
from subscriptions.api.serializers.features_serializer import (
    FeatureCreateSerializer,
    FeatureDetailSerializer,
)

logger = logging.getLogger(__name__)


class FeatureListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        features = Feature.objects.all().order_by("name")
        serializer = FeatureDetailSerializer(features, many=True)
        return Response({
            "success": True,
            "count": features.count(),
            "data": serializer.data,
        })

    def post(self, request):
        serializer = FeatureCreateSerializer(data=request.data)

        if not serializer.is_valid():
            return Response({
                "success": False,
                "message": "Validation failed.",
                "errors": serializer.errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            feature = serializer.save()
            logger.info(f"[Feature] Created: {feature.name} ({feature.code})")
            return Response({
                "success": True,
                "message": f"Feature '{feature.name}' created successfully.",
                "data": FeatureDetailSerializer(feature).data,
            }, status=status.HTTP_201_CREATED)

        except Exception as exc:
            logger.exception("Unexpected error creating feature")
            return Response({
                "success": False,
                "message": "Something went wrong. Please try again.",
                "detail": str(exc),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class FeatureDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_feature(self, pk):
        try:
            return Feature.objects.get(pk=pk)
        except Feature.DoesNotExist:
            return None

    def patch(self, request, pk):
        feature = self._get_feature(pk)
        if not feature:
            return Response({"success": False, "message": "Feature not found."}, status=404)

        serializer = FeatureCreateSerializer(feature, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response({
                "success": False,
                "errors": serializer.errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        feature = serializer.save()
        return Response({
            "success": True,
            "message": f"Feature '{feature.name}' updated.",
            "data": FeatureDetailSerializer(feature).data,
        })

    def delete(self, request, pk):
        feature = self._get_feature(pk)
        if not feature:
            return Response({"success": False, "message": "Feature not found."}, status=404)

        name = feature.name
        feature.delete()
        return Response({
            "success": True,
            "message": f"Feature '{name}' deleted.",
        })