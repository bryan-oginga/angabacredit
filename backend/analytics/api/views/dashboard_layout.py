"""
GET/PATCH /api/v1/analytics/dashboard-layout/

Which optional sections the staff dashboard shows, for the whole workspace.
Any staff member reads it; only a business admin changes it (from the
Customize panel on the dashboard).
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from loans.api.views.collection_sheets import IsStaff

FIELDS = {
    "book_cards": "dashboard_book_cards",
    "portfolio_cards": "dashboard_portfolio_cards",
    "recent_transactions": "dashboard_recent_transactions",
}


def _gov():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first() or GovernanceSettings.objects.create()


def _layout(gov):
    return {key: getattr(gov, field) for key, field in FIELDS.items()}


class DashboardLayoutView(APIView):
    permission_classes = [IsAuthenticated, IsStaff]

    def get(self, request):
        return Response(_layout(_gov()))

    def patch(self, request):
        tenant_user = getattr(request.user, "tenant_profile", None)
        if getattr(tenant_user, "role", None) != "business_admin":
            return Response({"detail": "Only an admin can change the dashboard layout."}, status=403)
        gov = _gov()
        changed = []
        for key, field in FIELDS.items():
            if key in request.data:
                value = request.data[key]
                if not isinstance(value, bool):
                    return Response({key: "Must be true or false."}, status=400)
                setattr(gov, field, value)
                changed.append(field)
        if changed:
            gov.save(update_fields=changed + ["updated_at"])
        return Response(_layout(gov))
