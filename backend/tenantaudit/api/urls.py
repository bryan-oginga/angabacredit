from django.urls import path, include
from rest_framework.routers import DefaultRouter
from tenantaudit.api.views.activity_view import ActivityActorsView, ActivityLogView
from tenantaudit.api.views.audit_view import AuditLogViewSet
from tenantaudit.api.views.compliance_report_view import ComplianceReportView

router = DefaultRouter()
router.register(r'audit-logs', AuditLogViewSet, basename='audit-log')

urlpatterns = [
    path('activity/', ActivityLogView.as_view(), name='activity-log'),
    path('activity/actors/', ActivityActorsView.as_view(), name='activity-actors'),
    path('compliance-report/', ComplianceReportView.as_view(), name='compliance-report'),
    path('', include(router.urls)),
]

# This automatically creates these endpoints:
# GET    /audit-logs/                    - List all audit logs
# GET    /audit-logs/{id}/               - Retrieve specific log
# GET    /audit-logs/stats/              - Get statistics
# GET    /audit-logs/by-category/        - Filter by category
# GET    /audit-logs/by-object/          - Filter by object
# GET    /audit-logs/export/             - Export to CSV
# GET    /audit-logs/access-logs/        - Get access logs only
# GET    /audit-logs/access-stats/       - Get access statistics