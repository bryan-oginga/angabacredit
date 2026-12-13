import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.api.serializers.plans_serializer import (
    SubscriptionPlanSerializer,
    SubscriptionPlanListSerializer,
)

logger = logging.getLogger(__name__)


class PlanListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """List all subscription plans"""
        plans = SubscriptionPlan.objects.prefetch_related(
            "features__feature"
        ).order_by("monthly_price")

        serializer = SubscriptionPlanListSerializer(plans, many=True)
        return Response({
            "success": True,
            "count": plans.count(),
            "data": serializer.data,
        })

    def post(self, request):
        """Create a new subscription plan"""
        serializer = SubscriptionPlanSerializer(data=request.data)

        if not serializer.is_valid():
            return Response({
                "success": False,
                "message": "Please fix the errors below.",
                "errors": serializer.errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            plan = serializer.save()
            logger.info(f"[Plan] Created: {plan.name} by {request.user.email}")
            return Response({
                "success": True,
                "message": f"Plan '{plan.name}' created successfully.",
                "data": SubscriptionPlanSerializer(plan).data,
            }, status=status.HTTP_201_CREATED)

        except Exception as exc:
            logger.exception("Unexpected error creating plan")
            return Response({
                "success": False,
                "message": "Something went wrong. Please try again.",
                "detail": str(exc),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class PlanDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_plan(self, pk):
        try:
            return SubscriptionPlan.objects.prefetch_related(
                "features__feature"
            ).get(pk=pk)
        except SubscriptionPlan.DoesNotExist:
            return None

    def get(self, request, pk):
        plan = self._get_plan(pk)
        if not plan:
            return Response({"success": False, "message": "Plan not found."}, status=404)

        return Response({
            "success": True,
            "data": SubscriptionPlanSerializer(plan).data,
        })

    def patch(self, request, pk):
        plan = self._get_plan(pk)
        if not plan:
            return Response({"success": False, "message": "Plan not found."}, status=404)

        serializer = SubscriptionPlanSerializer(plan, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response({
                "success": False,
                "message": "Validation failed.",
                "errors": serializer.errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        plan = serializer.save()
        logger.info(f"[Plan] Updated: {plan.name} by {request.user.email}")
        return Response({
            "success": True,
            "message": f"Plan '{plan.name}' updated successfully.",
            "data": SubscriptionPlanSerializer(plan).data,
        })

    def delete(self, request, pk):
        plan = self._get_plan(pk)
        if not plan:
            return Response({"success": False, "message": "Plan not found."}, status=404)

        # Check if any clients are on this plan
        if hasattr(plan, 'clientsubscription_set'):
            active_subs = plan.clientsubscription_set.filter(
                subscription_status="active"
            ).count()
            if active_subs > 0:
                return Response({
                    "success": False,
                    "message": f"Cannot delete — {active_subs} active client(s) are on this plan.",
                }, status=status.HTTP_400_BAD_REQUEST)

        name = plan.name
        plan.delete()
        logger.info(f"[Plan] Deleted: {name} by {request.user.email}")
        return Response({
            "success": True,
            "message": f"Plan '{name}' deleted successfully.",
        })