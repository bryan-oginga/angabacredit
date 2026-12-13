from django.http import JsonResponse
from django.shortcuts import redirect
from django.conf import settings
import logging

logger = logging.getLogger(__name__)

class TenantNotFoundRedirectMiddleware:
    """
    Middleware to handle tenant not found errors gracefully.
    - For API requests: return JSON error
    - For web requests: redirect to main site
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        """
        Handle tenant resolution exceptions.
        """
        from clients.models import Client
        
        # Only handle Client.DoesNotExist exceptions
        if not isinstance(exception, Client.DoesNotExist):
            return None
        
        logger.warning(
            f"Tenant not found - Path: {request.path}, "
            f"Host: {request.get_host()}, "
            f"X-Tenant: {request.headers.get('X-Tenant')}"
        )
        
        # For API requests, return JSON error (don't redirect)
        if request.path.startswith('/api/'):
            return JsonResponse({
                'error': 'Tenant not found',
                'message': 'The requested tenant does not exist or is not accessible',
                'x_tenant_header': request.headers.get('X-Tenant'),
                'hostname': request.get_host(),
                'path': request.path
            }, status=404)
        
        # For web requests, redirect to main landing page
        # Never redirect to the host we're already on — that's an endless loop.
        on_base_domain = request.get_host().split(':')[0] == settings.BASE_DOMAIN
        if (
            hasattr(settings, 'SHOW_PUBLIC_IF_NO_TENANT_FOUND')
            and settings.SHOW_PUBLIC_IF_NO_TENANT_FOUND
            and not on_base_domain
        ):
            # Redirect to public schema (main site)
            return redirect(f"https://{settings.BASE_DOMAIN}")
        
        # If no redirect configured, return JSON error anyway
        return JsonResponse({
            'error': 'Tenant not found',
            'message': 'The requested tenant does not exist'
        }, status=404)