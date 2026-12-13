from django.urls import path, include
from rest_framework.routers import DefaultRouter
from publicaudit.api.views.audit_view import PublicAuditLogViewSet

router = DefaultRouter()
router.register(r'platform-audit-logs', PublicAuditLogViewSet, basename='platform-audit-log')

urlpatterns = [
    path('', include(router.urls)),
]

# GET /platform-audit-logs/                 - List all platform-level audit logs
# GET /platform-audit-logs/{id}/            - Retrieve a specific log
# GET /platform-audit-logs/stats/           - Platform-wide stats (logins, admin actions)
# GET /platform-audit-logs/admin-actions/   - Tenant lifecycle actions only
# GET /platform-audit-logs/by-category/     - Filter by category
# GET /platform-audit-logs/export/          - Export to CSV
