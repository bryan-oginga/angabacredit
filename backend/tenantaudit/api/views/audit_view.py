from datetime import timedelta
import csv

from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import filters

from django_filters.rest_framework import DjangoFilterBackend

from tenantaudit.models.audit_log import TenantAuditLog
from tenant_accounts.permissions.base import can
from tenantaudit.api.serializers.audit_serializer import (
    AuditLogSerializer,
    AccessLogSerializer,
    AuditLogStatsSerializer,
    AccessLogStatsSerializer,
)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Comprehensive audit log management viewset
    Provides listing, filtering, stats, and export functionality
    """
    queryset = TenantAuditLog.objects.select_related('user', 'content_type')
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, can("tenantaudit", "view")]
    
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
        """
        Get audit log statistics
        GET /audit-logs/stats/
        """
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_ago = now - timedelta(days=7)
        
        queryset = self.get_queryset()
        
        # Total logs
        total_logs = queryset.count()
        
        # Logs by category
        logs_by_category = dict(
            queryset.values('category')
            .annotate(count=Count('id'))
            .values_list('category', 'count')
        )
        
        # Logs by action
        logs_by_action = dict(
            queryset.values('action')
            .annotate(count=Count('id'))
            .values_list('action', 'count')
        )
        
        # Top users (most active)
        top_users = list(
            queryset.filter(user__isnull=False)
            .values('user__email', 'user__first_name', 'user__last_name')
            .annotate(count=Count('id'))
            .order_by('-count')[:10]
        )

        # Recent activities (last 10)
        recent_activities = AuditLogSerializer(
            queryset.order_by('-created_at')[:10],
            many=True
        ).data
        
        # Activity trends (last 7 days)
        activity_trends = []
        for i in range(7):
            day = today_start - timedelta(days=i)
            day_end = day + timedelta(days=1)
            count = queryset.filter(
                created_at__gte=day,
                created_at__lt=day_end
            ).count()
            activity_trends.append({
                'date': day.strftime('%Y-%m-%d'),
                'count': count
            })
        
        # Unique users
        unique_users = queryset.filter(
            user__isnull=False
        ).values('user').distinct().count()
        
        # Login stats — action/category values are lowercase (see
        # TenantAuditLog.ACTION_CHOICES); failed logins are logged as
        # action='login' with metadata={'success': False} by
        # tenantaudit.utils.log_access, not as a separate action value.
        total_logins = queryset.filter(
            action='login', metadata__success=True
        ).count()

        total_logouts = queryset.filter(
            action='logout'
        ).count()

        failed_attempts = queryset.filter(
            action='login', metadata__success=False
        ).count()

        locked_accounts = queryset.filter(
            action='lock'
        ).count()

        stats_data = {
            'total_logs': total_logs,
            'logs_by_category': logs_by_category,
            'logs_by_action': logs_by_action,
            'top_users': top_users,
            'recent_activities': recent_activities,
            'activity_trends': activity_trends,
            'unique_users': unique_users,
            'total_logins': total_logins,
            'total_logouts': total_logouts,
            'failed_attempts': failed_attempts,
            'locked_accounts': locked_accounts,
        }
        
        serializer = AuditLogStatsSerializer(stats_data)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def by_category(self, request):
        """
        Filter audit logs by category
        GET /audit-logs/by-category/?category=AUTHENTICATION
        """
        category = request.query_params.get('category')
        
        if not category:
            return Response(
                {'error': 'Category parameter is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        queryset = self.get_queryset().filter(category=category)
        page = self.paginate_queryset(queryset)
        
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def by_object(self, request):
        """
        Get audit logs for a specific object
        GET /audit-logs/by-object/?content_type=1&object_id=123
        """
        content_type = request.query_params.get('content_type')
        object_id = request.query_params.get('object_id')
        
        if not content_type or not object_id:
            return Response(
                {'error': 'Both content_type and object_id are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        queryset = self.get_queryset().filter(
            content_type_id=content_type,
            object_id=object_id,
        )
        
        page = self.paginate_queryset(queryset)
        
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def export(self, request):
        """
        Export audit logs as CSV
        GET /audit-logs/export/
        """
        queryset = self.filter_queryset(self.get_queryset())
        
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="audit_logs.csv"'
        
        writer = csv.writer(response)
        writer.writerow([
            'ID',
            'Category',
            'Action',
            'User',
            'User Role',
            'IP Address',
            'Device Type',
            'Browser',
            'Content Type',
            'Object ID',
            'Session Key',
            'Created At',
        ])
        
        for log in queryset:
            # Parse device info
            device_type = 'Unknown'
            browser = 'Unknown'
            if log.user_agent:
                ua = log.user_agent.lower()
                if 'mobile' in ua or 'android' in ua:
                    device_type = 'Mobile'
                elif 'tablet' in ua or 'ipad' in ua:
                    device_type = 'Tablet'
                else:
                    device_type = 'Desktop'
                
                if 'chrome' in ua:
                    browser = 'Chrome'
                elif 'firefox' in ua:
                    browser = 'Firefox'
                elif 'safari' in ua:
                    browser = 'Safari'
                elif 'edge' in ua:
                    browser = 'Edge'
            
            writer.writerow([
                log.id,
                log.get_category_display(),
                log.get_action_display(),
                log.user.email if log.user else 'Anonymous',
                log.user.role if log.user and hasattr(log.user, 'role') else '',
                log.ip_address or '',
                device_type,
                browser,
                log.content_type.model if log.content_type else '',
                log.object_id or '',
                log.session_key or '',
                log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        
        return response
    
    def _sign_in_events(self, request):
        """
        Logins, logouts, lockouts and security events — not the per-request
        page views the request middleware also files under "access".
        """
        queryset = self.get_queryset().filter(
            Q(category='access') | Q(category='security')
        ).exclude(action__in=['view', 'error'])
        params = request.query_params
        if params.get('action'):
            queryset = queryset.filter(action=params['action'])
        if params.get('start_date'):
            queryset = queryset.filter(created_at__date__gte=params['start_date'])
        if params.get('end_date'):
            queryset = queryset.filter(created_at__date__lte=params['end_date'])
        term = (params.get('search') or '').strip()
        if term:
            queryset = queryset.filter(
                Q(user__email__icontains=term) | Q(user__first_name__icontains=term)
                | Q(user__last_name__icontains=term) | Q(ip_address__icontains=term)
                | Q(metadata__email__icontains=term)
            )
        return queryset

    @action(detail=False, methods=['get'], url_path='access-logs')
    def access_logs(self, request):
        """
        Sign-in history.
        GET /audit-logs/access-logs/   (?export=csv to download)
        """
        queryset = self._sign_in_events(request)
        if request.query_params.get('export') == 'csv':
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="access_logs.csv"'
            writer = csv.writer(response)
            writer.writerow(['Time', 'User', 'Event', 'Result', 'IP address', 'Browser'])
            for log in queryset[:20000]:
                data = AccessLogSerializer(log).data
                writer.writerow([log.created_at.strftime('%Y-%m-%d %H:%M:%S'), data['user_full_name'],
                                 data['action_display'], 'OK' if (log.metadata or {}).get('success', True) else 'Failed',
                                 log.ip_address or '', (data.get('device_info') or {}).get('browser', '')])
            return response

        page = self.paginate_queryset(queryset)
        
        if page is not None:
            serializer = AccessLogSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = AccessLogSerializer(queryset, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='access-stats')
    def access_stats(self, request):
        """
        Get access log statistics
        GET /audit-logs/access-stats/
        """
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_ago = now - timedelta(days=7)
        
        queryset = self.get_queryset().filter(
            Q(category='access') | Q(category='security')
        )

        # Login stats
        total_logins = queryset.filter(
            action='login', metadata__success=True,
            created_at__gte=today_start
        ).count()

        total_logouts = queryset.filter(
            action='logout',
            created_at__gte=today_start
        ).count()

        failed_attempts = queryset.filter(
            action='login', metadata__success=False,
            created_at__gte=today_start
        ).count()

        locked_accounts = queryset.filter(
            action='lock',
            created_at__gte=today_start
        ).count()
        
        # Unique users (today)
        unique_users = queryset.filter(
            user__isnull=False,
            created_at__gte=today_start
        ).values('user').distinct().count()
        
        # Top users
        top_users = list(
            queryset.filter(user__isnull=False)
            .values('user__email', 'user__first_name', 'user__last_name')
            .annotate(count=Count('id'))
            .order_by('-count')[:10]
        )
        
        # Login trends (last 7 days)
        login_trends = []
        for i in range(7):
            day = today_start - timedelta(days=i)
            day_end = day + timedelta(days=1)
            count = queryset.filter(
                action='login', metadata__success=True,
                created_at__gte=day,
                created_at__lt=day_end
            ).count()
            login_trends.append({
                'date': day.strftime('%Y-%m-%d'),
                'count': count
            })
        
        stats_data = {
            'total_logins': total_logins,
            'total_logouts': total_logouts,
            'failed_attempts': failed_attempts,
            'locked_accounts': locked_accounts,
            'unique_users': unique_users,
            'top_users': top_users,
            'login_trends': login_trends,
        }
        
        serializer = AccessLogStatsSerializer(stats_data)
        return Response(serializer.data)