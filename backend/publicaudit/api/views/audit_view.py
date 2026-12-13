from datetime import timedelta
import csv

from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser
from rest_framework import filters

from django_filters.rest_framework import DjangoFilterBackend

from publicaudit.models.audit_log import PublicAuditLog
from publicaudit.api.serializers.audit_serializer import (
    PublicAuditLogSerializer,
    PublicAuditLogStatsSerializer,
)


class PublicAuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Platform-level (public schema) audit trail: super-admin logins, and
    every tenant lifecycle mutation (suspend/reactivate/archive/delete,
    trial/grace edits, subscription/invoice changes) made from the admin
    portal. Complements tenantaudit, which covers per-tenant activity.
    """
    queryset = PublicAuditLog.objects.select_related('user', 'content_type')
    serializer_class = PublicAuditLogSerializer
    permission_classes = [IsAdminUser]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = {
        'category': ['exact'],
        'action': ['exact'],
        'user': ['exact'],
        'created_at': ['gte', 'lte'],
    }

    search_fields = [
        'user__email',
        'user__first_name',
        'user__last_name',
        'ip_address',
    ]

    ordering_fields = ['created_at', 'category', 'action']
    ordering = ['-created_at']

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """GET /platform-audit-logs/stats/"""
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        queryset = self.get_queryset()

        total_logs = queryset.count()

        logs_by_category = dict(
            queryset.values('category').annotate(count=Count('id')).values_list('category', 'count')
        )
        logs_by_action = dict(
            queryset.values('action').annotate(count=Count('id')).values_list('action', 'count')
        )

        recent_activities = PublicAuditLogSerializer(
            queryset.order_by('-created_at')[:10], many=True
        ).data

        activity_trends = []
        for i in range(7):
            day = today_start - timedelta(days=i)
            day_end = day + timedelta(days=1)
            count = queryset.filter(created_at__gte=day, created_at__lt=day_end).count()
            activity_trends.append({'date': day.strftime('%Y-%m-%d'), 'count': count})

        total_logins = queryset.filter(action='login').count()
        total_logouts = queryset.filter(action='logout').count()
        failed_attempts = queryset.filter(action='login_failed').count()

        stats_data = {
            'total_logs': total_logs,
            'logs_by_category': logs_by_category,
            'logs_by_action': logs_by_action,
            'recent_activities': recent_activities,
            'activity_trends': activity_trends,
            'total_logins': total_logins,
            'total_logouts': total_logouts,
            'failed_attempts': failed_attempts,
        }

        serializer = PublicAuditLogStatsSerializer(stats_data)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='admin-actions')
    def admin_actions(self, request):
        """
        GET /platform-audit-logs/admin-actions/
        Tenant lifecycle feed only — the actions a super-admin took
        against a specific client (suspend, reactivate, archive, delete,
        trial/grace edits, subscription/invoice changes).
        """
        queryset = self.get_queryset().filter(category='admin')
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='by-category')
    def by_category(self, request):
        """GET /platform-audit-logs/by-category/?category=admin"""
        category = request.query_params.get('category')
        if not category:
            return Response({'error': 'Category parameter is required'}, status=status.HTTP_400_BAD_REQUEST)

        queryset = self.get_queryset().filter(category=category)
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def export(self, request):
        """GET /platform-audit-logs/export/"""
        queryset = self.filter_queryset(self.get_queryset())

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="platform_audit_logs.csv"'

        writer = csv.writer(response)
        writer.writerow([
            'ID', 'Category', 'Action', 'User', 'IP Address',
            'Content Type', 'Object ID', 'Created At',
        ])
        for log in queryset:
            writer.writerow([
                log.id,
                log.get_category_display(),
                log.get_action_display(),
                log.user.email if log.user else 'Anonymous',
                log.ip_address or '',
                log.content_type.model if log.content_type else '',
                log.object_id or '',
                log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])

        return response
